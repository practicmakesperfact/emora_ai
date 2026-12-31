"""add_client_message_id_to_messages

Revision ID: f696efb77059
Revises: 215e40008cd1
Create Date: 2026-12-27 00:55:38.775246

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f696efb77059'
down_revision: Union[str, Sequence[str], None] = '215e40008cd1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
