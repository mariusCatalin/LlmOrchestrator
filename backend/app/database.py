"""
SQLite database for conversation history.
"""

import aiosqlite
from pathlib import Path

DATABASE_PATH = Path(__file__).resolve().parent.parent / "data" / "orchestrator.db"


async def get_db() -> aiosqlite.Connection:
    """Get a database connection, creating the database if needed."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = await aiosqlite.connect(str(DATABASE_PATH))
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA journal_mode=WAL")
    await db.execute("PRAGMA foreign_keys=ON")
    return db


async def init_db() -> None:
    """Create tables if they don't exist."""
    db = await get_db()
    try:
        await db.executescript("""
            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL DEFAULT 'New Conversation',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS individual_responses (
                id TEXT PRIMARY KEY,
                message_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                model TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                tokens_in INTEGER DEFAULT 0,
                tokens_out INTEGER DEFAULT 0,
                cost_usd REAL DEFAULT 0.0,
                latency_ms REAL DEFAULT 0.0,
                error TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (message_id) REFERENCES messages(id) ON DELETE CASCADE
            );

            CREATE INDEX IF NOT EXISTS idx_messages_conversation
                ON messages(conversation_id);
            CREATE INDEX IF NOT EXISTS idx_responses_message
                ON individual_responses(message_id);
        """)
        await db.commit()
    finally:
        await db.close()


async def create_conversation(conv_id: str, title: str = "New Conversation") -> dict:
    """Create a new conversation."""
    db = await get_db()
    try:
        await db.execute(
            "INSERT INTO conversations (id, title) VALUES (?, ?)",
            (conv_id, title),
        )
        await db.commit()
        return {"id": conv_id, "title": title}
    finally:
        await db.close()


async def save_message(
    msg_id: str,
    conversation_id: str,
    role: str,
    content: str,
) -> None:
    """Save a chat message."""
    db = await get_db()
    try:
        await db.execute(
            "INSERT INTO messages (id, conversation_id, role, content) VALUES (?, ?, ?, ?)",
            (msg_id, conversation_id, role, content),
        )
        await db.execute(
            "UPDATE conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (conversation_id,),
        )
        await db.commit()
    finally:
        await db.close()


async def update_message_content(msg_id: str, content: str) -> None:
    """Update a saved message's content."""
    db = await get_db()
    try:
        await db.execute(
            "UPDATE messages SET content = ? WHERE id = ?",
            (content, msg_id),
        )
        await db.commit()
    finally:
        await db.close()


async def save_individual_response(
    resp_id: str,
    message_id: str,
    provider: str,
    model: str,
    content: str,
    tokens_in: int,
    tokens_out: int,
    cost_usd: float,
    latency_ms: float,
    error: str | None = None,
) -> None:
    """Save an individual LLM response."""
    db = await get_db()
    try:
        await db.execute(
            """INSERT INTO individual_responses
               (id, message_id, provider, model, content, tokens_in, tokens_out,
                cost_usd, latency_ms, error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (resp_id, message_id, provider, model, content, tokens_in, tokens_out,
             cost_usd, latency_ms, error),
        )
        await db.commit()
    finally:
        await db.close()


async def get_conversations(limit: int = 50) -> list[dict]:
    """List recent conversations."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?",
            (limit,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
    finally:
        await db.close()


async def get_conversation_messages(conversation_id: str) -> list[dict]:
    """Get all messages in a conversation with their individual responses."""
    db = await get_db()
    try:
        cursor = await db.execute(
            "SELECT * FROM messages WHERE conversation_id = ? ORDER BY created_at",
            (conversation_id,),
        )
        messages = [dict(row) for row in await cursor.fetchall()]

        for msg in messages:
            cursor = await db.execute(
                "SELECT * FROM individual_responses WHERE message_id = ? ORDER BY created_at",
                (msg["id"],),
            )
            msg["individual_responses"] = [dict(row) for row in await cursor.fetchall()]

        return messages
    finally:
        await db.close()


async def update_conversation_title(conversation_id: str, title: str) -> None:
    """Update a conversation's title."""
    db = await get_db()
    try:
        await db.execute(
            "UPDATE conversations SET title = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (title, conversation_id),
        )
        await db.commit()
    finally:
        await db.close()


async def delete_conversation(conversation_id: str) -> None:
    """Delete a conversation and all its messages."""
    db = await get_db()
    try:
        await db.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,))
        await db.commit()
    finally:
        await db.close()
