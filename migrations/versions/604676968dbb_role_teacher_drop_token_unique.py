"""role teacher + drop token unique

Revision ID: 604676968dbb
Revises: eb9b4e59bec8
Create Date: 2025-09-20 00:35:55.235865

"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mysql

# revision identifiers, used by Alembic.
revision = '604676968dbb'
down_revision = 'eb9b4e59bec8'
branch_labels = None
depends_on = None

def upgrade():
    conn = op.get_bind()

    # 1) Extend enum on `user`.`role` to include TEACHER (MySQL)
    # If TEACHER already included, this ALTER is effectively idempotent.
    conn.execute(sa.text("""
        ALTER TABLE `user`
        MODIFY `role` ENUM('STUDENT','TEACHER','SUPERVISOR') NOT NULL DEFAULT 'STUDENT'
    """))

    # 2) Drop the unique index on token(user_id, meal_date, time_slot) if it exists.
    # Depending on how it was created before, the index name might differ.
    candidate_names = (
        "uq_token_user_date_slot",                 # our earlier recommended name
        "token_user_id_meal_date_time_slot_key",   # sometimes Alembic generates this style
        "ix_token_user_date_slot",                 # fallback
    )

    idx_name_found = None
    for name in candidate_names:
        row = conn.execute(
            sa.text("""
                SELECT 1
                FROM INFORMATION_SCHEMA.STATISTICS
                WHERE TABLE_SCHEMA = DATABASE()
                  AND TABLE_NAME = 'token'
                  AND INDEX_NAME = :name
                LIMIT 1
            """),
            {"name": name},
        ).first()
        if row:
            idx_name_found = name
            break

    if idx_name_found:
        conn.execute(sa.text(f"DROP INDEX `{idx_name_found}` ON `token`"))

def downgrade():
    conn = op.get_bind()

    # Revert enum (remove TEACHER)
    conn.execute(sa.text("""
        ALTER TABLE `user`
        MODIFY `role` ENUM('STUDENT','SUPERVISOR') NOT NULL DEFAULT 'STUDENT'
    """))

    # (Optional) re-create the unique index if you want to fully revert:
    # conn.execute(sa.text(
    #     "CREATE UNIQUE INDEX `uq_token_user_date_slot` "
    #     "ON `token` (`user_id`,`meal_date`,`time_slot`)"
    # ))