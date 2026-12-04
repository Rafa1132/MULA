"""Row-level security, step 2: each account's own rows (the personal tables), and passwords kept
where only sign-in can read them.

Revision ID: 0019_rls_personal
Revises: 0018_remove_runtime_agents
Create Date: 2026-12-04

Who is asking comes from `current_setting('mula.account_id', true)`, which `database()` sets per
transaction once a request knows its account (src/common/database.py, `act_as`). Nobody known, or
the empty string a finished transaction leaves behind, means no rows: the rules fail closed.

- `sessions`, `onboarding`, `library_workspaces`, `linked_agents`, `connect_keys`,
  `oauth_authorizations`: an account sees and changes its own rows only.
- `workspaces`: its owner's; `workspace_members`: the account's own memberships.
- `accounts`: any signed-in account reads any account's row, which is now only its id, username and
  settings: names stay on cards and in chats after someone leaves a project, and a username was
  never secret (adding a teammate by username already says whether it exists). An account changes
  only its own row.
- `account_credentials` (new): each account's salt and password hash, moved out of `accounts`.
  Row-level security is on with no rule at all, so the app's login reads none of it, not even its
  own; only the system login (sign-up, sign-in) and the table owner do.

The table owner (migrations) and the system login (`mula_system`, BYPASSRLS: sign-in, key checks,
OAuth, webhooks) are not limited by these rules. The project tables get theirs in step 3.
"""
from alembic import op

revision = "0019_rls_personal"
down_revision = "0018_remove_runtime_agents"
branch_labels = None
depends_on = None

# Tables whose rows belong to one account, and the column that names it.
OWN_ROWS = (
    ("sessions", "account_id"),
    ("onboarding", "account_id"),
    ("library_workspaces", "account_id"),
    ("linked_agents", "account_id"),
    ("connect_keys", "account_id"),
    ("oauth_authorizations", "account_id"),
    ("workspaces", "owner_account_id"),
    ("workspace_members", "account_id"),
)
ME = "(SELECT mula_account())"  # in a subquery, so PostgreSQL works it out once per query
ACCOUNT_POLICIES = ("read_when_signed_in", "change_self_insert", "change_self_update", "change_self_delete")


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION mula_account() RETURNS text LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('mula.account_id', true), '')
        $$
    """)

    # Passwords move to a table of their own, readable only by sign-in (the system login).
    op.execute("""
        CREATE TABLE account_credentials (
            account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
            salt TEXT NOT NULL,
            password_hash TEXT NOT NULL
        )
    """)
    op.execute("INSERT INTO account_credentials (account_id, salt, password_hash) SELECT id, salt, password_hash FROM accounts")
    op.execute("ALTER TABLE accounts DROP COLUMN salt, DROP COLUMN password_hash")
    op.execute("ALTER TABLE account_credentials ENABLE ROW LEVEL SECURITY")  # and no policy: nobody but the system

    for table, column in OWN_ROWS:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY own_rows ON {table} USING ({column} = {ME}) WITH CHECK ({column} = {ME})")

    op.execute("ALTER TABLE accounts ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY read_when_signed_in ON accounts FOR SELECT USING ({ME} IS NOT NULL)")
    op.execute(f"CREATE POLICY change_self_insert ON accounts FOR INSERT WITH CHECK (id = {ME})")
    op.execute(f"CREATE POLICY change_self_update ON accounts FOR UPDATE USING (id = {ME}) WITH CHECK (id = {ME})")
    op.execute(f"CREATE POLICY change_self_delete ON accounts FOR DELETE USING (id = {ME})")


def downgrade() -> None:
    for name in ACCOUNT_POLICIES:
        op.execute(f"DROP POLICY {name} ON accounts")
    op.execute("ALTER TABLE accounts DISABLE ROW LEVEL SECURITY")
    for table, _ in OWN_ROWS:
        op.execute(f"DROP POLICY own_rows ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE accounts ADD COLUMN salt TEXT, ADD COLUMN password_hash TEXT")
    op.execute("""UPDATE accounts SET salt = c.salt, password_hash = c.password_hash
                  FROM account_credentials c WHERE c.account_id = accounts.id""")
    op.execute("ALTER TABLE accounts ALTER COLUMN salt SET NOT NULL, ALTER COLUMN password_hash SET NOT NULL")
    op.execute("DROP TABLE account_credentials")
    op.execute("DROP FUNCTION mula_account()")
