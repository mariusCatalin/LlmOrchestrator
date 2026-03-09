"""
Conversation history routes.
"""

from fastapi import APIRouter

from ..database import (
    delete_conversation,
    get_conversation_messages,
    get_conversations,
    update_conversation_title,
)

router = APIRouter(prefix="/api", tags=["history"])


@router.get("/history")
async def list_conversations():
    """List all conversations, most recent first."""
    conversations = await get_conversations()
    return {"conversations": conversations}


@router.get("/history/{conversation_id}")
async def get_conversation(conversation_id: str):
    """Get a full conversation with all messages and individual responses."""
    messages = await get_conversation_messages(conversation_id)
    return {"conversation_id": conversation_id, "messages": messages}


@router.delete("/history/{conversation_id}")
async def delete_conv(conversation_id: str):
    """Delete a conversation."""
    await delete_conversation(conversation_id)
    return {"status": "deleted"}
