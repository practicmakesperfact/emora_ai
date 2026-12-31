"""add_client_message_id

Revision ID: a1b2c3d4e5f6
Revises: 215e40008cd1
Create Date: 2026-11-10 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f6'
down_revision = 'f696efb77059'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    Add client_message_id column to messages table.
    
    This UUID is generated on the client for idempotency. If a retry sends
    the same client_message_id, we can detect and prevent duplicate inserts.
    
    Nullable: existing messages don't have one (pre-migration).
    Unique constraint scoped to conversation_id to allow same UUID across
    different conversations.
    """
    # Add the column (nullable)
    op.add_column('messages', sa.Column('client_message_id', sa.String(length=36), nullable=True))
    
    # Create a unique constraint: (conversation_id, client_message_id)
    # This prevents duplicate messages within a conversation but allows the same
    # UUID to be reused across different conversations (unlikely but allowed)
    op.create_index(
        'ix_messages_client_message_id',
        'messages',
        ['conversation_id', 'client_message_id'],
        unique=True,
        postgresql_where=sa.text('client_message_id IS NOT NULL')  # Partial index (NULL values allowed)
    )


def downgrade() -> None:
    """Remove client_message_id from messages table."""
    op.drop_index('ix_messages_client_message_id', table_name='messages')
    op.drop_column('messages', 'client_message_id')
