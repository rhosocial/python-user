# apps/user_app/src/rhosocial/user_app/cli/token.py
"""Opaque local token commands: mint, revoke and inspect.

A token is a credential, not a setting: the raw value is printed exactly once,
on stdout, and the database keeps only its SHA-256 digest.  The summary (row id,
scopes, expiry) goes to stderr so the token can be captured with command
substitution without mixing the two:

    rar-user token issue --user 7 --scope ghat.runs:read,user.self:read > token.txt
"""

import sys

from ._common import resolve_backend


def _user(user_id: int):
    from rhosocial.user.models.identity.models import User

    user = User.find_one(user_id)
    if user is None:
        print(f"User id={user_id} not found", file=sys.stderr)
        sys.exit(1)
    return user


def _refuse_unusable_account(user_id: int) -> None:
    """Stop before minting what verification would refuse from the first use.

    Every token check re-reads the account, so a minted credential for an
    account without a profile row (the default profile-required deployment)
    or for a disabled account could never work.
    """
    from rhosocial.user.identity.session import (
        ACTIVE_STATUS,
        NO_PROFILE_STATUS,
        UserAccountSource,
    )
    from rhosocial.user_app.profile import UserInfo

    state = UserAccountSource(status_model=UserInfo).load(str(user_id))
    if state is not None and state.status == ACTIVE_STATUS:
        return
    if state is not None and state.status == NO_PROFILE_STATUS:
        reason = "has no profile row and is not active"
    elif state is not None:
        reason = f"is {state.status}"
    else:
        reason = "has no account state"
    print(
        f"Error: user id={user_id} {reason}; a token minted now would never "
        f"verify (mint refused)",
        file=sys.stderr,
    )
    sys.exit(1)


def cmd_issue(args):
    from rhosocial.user.models.identity.token import (
        LocalScopes,
        LocalTokenExpiry,
        LocalTokenIssuer,
    )

    resolve_backend(args)
    user = _user(args.user)
    _refuse_unusable_account(user.id)
    try:
        expires_at = LocalTokenExpiry.parse(args.expires)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(2)
    issued = LocalTokenIssuer.issue(
        user.id,
        LocalScopes.from_csv(args.scope),
        expires_at=expires_at,
    )
    print(issued.token)
    print(f"issued {issued.describe()}", file=sys.stderr)


def cmd_revoke(args):
    from rhosocial.user.models.identity.token import LocalTokenIssuer

    resolve_backend(args)
    if args.id is None and not args.token:
        print("Error: revoke needs --id or --token", file=sys.stderr)
        sys.exit(2)
    revoked = LocalTokenIssuer.revoke(args.id, token=args.token or None)
    if not revoked:
        print("Error: no matching token", file=sys.stderr)
        sys.exit(1)
    print(f"revoked {revoked} token(s)")


def cmd_list(args):
    from rhosocial.user.models.identity.token import LocalToken

    resolve_backend(args)
    rows = LocalToken.query()
    if args.user is not None:
        rows = rows.where(LocalToken.c.user_id == args.user)
    rows = rows.all()
    if not rows:
        print("(no tokens)")
        return
    for row in rows:
        ends = "never" if row.expires_at is None else row.expires_at.isoformat()
        state = "revoked" if row.revoked_at is not None else "active"
        print(f"{row.id}\tuser={row.user_id}\tstate={state}\t{row.scopes}\t{ends}")


def register(group_parser):
    """Wire the ``token`` group's verbs."""
    sub = group_parser.add_subparsers()

    issue = sub.add_parser("issue", help="Mint a token (prints it once)")
    issue.add_argument("--user", type=int, required=True,
                       help="Local user id the token belongs to")
    issue.add_argument("--scope", required=True,
                       help="Comma-separated scope list, e.g. ghat.runs:read")
    issue.add_argument("--expires", default=None,
                       help="Duration (30m, 12h, 7d) or ISO-8601 instant")
    issue.set_defaults(func=cmd_issue)

    revoke = sub.add_parser("revoke", help="Revoke an issued token")
    revoke.add_argument("--id", type=int, default=None, help="Row id to revoke")
    revoke.add_argument("--token", default=None,
                        help="Raw token (looked up by its digest)")
    revoke.set_defaults(func=cmd_revoke)

    listing = sub.add_parser("list", help="List issued tokens (never their values)")
    listing.add_argument("--user", type=int, default=None)
    listing.set_defaults(func=cmd_list)
