"""add user_code

Revision ID: f1ca08edae23
Revises: bc2246cbddd9
Create Date: 2025-09-17 23:34:56.918734
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "f1ca08edae23"
down_revision = "bc2246cbddd9"
branch_labels = None
depends_on = None


def upgrade():
    # 1) Add column (nullable) so we can backfill first
    op.add_column("user", sa.Column("user_code", sa.String(length=20), nullable=True))

    # 2) Backfill codes for existing rows (MySQL-safe quoting with backticks)
    op.execute(
        sa.text(
            "UPDATE `user` "
            "SET `user_code` = CONCAT('MMH', LPAD(`id`, 6, '0')) "
            "WHERE `user_code` IS NULL OR `user_code` = ''"
        )
    )

    # 3) Enforce NOT NULL
    op.alter_column(
        "user",
        "user_code",
        existing_type=sa.String(length=20),
        nullable=False,
    )

    # 4) Unique index
    op.create_index("ix_user_user_code", "user", ["user_code"], unique=True)


def downgrade():
    op.drop_index("ix_user_user_code", table_name="user")
    op.drop_column("user", "user_code")