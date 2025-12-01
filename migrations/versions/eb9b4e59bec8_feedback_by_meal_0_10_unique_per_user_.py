"""feedback by meal (0-10, unique per user/date/slot)

Revision ID: eb9b4e59bec8
Revises: f1ca08edae23
Create Date: 2025-09-18 00:03:35.481015

"""


from alembic import op
import sqlalchemy as sa

# Keep these as Alembic generated in your file
revision = 'eb9b4e59bec8'
down_revision = 'f1ca08edae23'
branch_labels = None
depends_on = None

def upgrade():
    conn = op.get_bind()

    # Add columns (nullable first to allow backfill)
    op.add_column("feedback", sa.Column("token_id", sa.Integer(), nullable=True))
    op.add_column("feedback", sa.Column("meal_date", sa.Date(), nullable=True))
    op.add_column("feedback", sa.Column("time_slot", sa.String(length=10), nullable=True))

    # Optional backfill if old feedback rows exist (safe no-op otherwise)
    conn.execute(sa.text("UPDATE `feedback` SET meal_date = DATE(created_at) WHERE meal_date IS NULL"))
    conn.execute(sa.text("UPDATE `feedback` SET time_slot = 'LUNCH' WHERE time_slot IS NULL"))

    # Enforce NOT NULL
    op.alter_column("feedback", "meal_date", existing_type=sa.Date(), nullable=False)
    op.alter_column("feedback", "time_slot", existing_type=sa.String(length=10), nullable=False)

    # FK to token (nullable)
    op.create_foreign_key(
        "fk_feedback_token", "feedback", "token", ["token_id"], ["id"], ondelete="SET NULL"
    )

    # One feedback per user per date+slot
    op.create_unique_constraint(
        "uq_feedback_user_date_slot", "feedback", ["user_id", "meal_date", "time_slot"]
    )

def downgrade():
    op.drop_constraint("uq_feedback_user_date_slot", "feedback", type_="unique")
    op.drop_constraint("fk_feedback_token", "feedback", type_="foreignkey")
    op.drop_column("feedback", "time_slot")
    op.drop_column("feedback", "meal_date")
    op.drop_column("feedback", "token_id")