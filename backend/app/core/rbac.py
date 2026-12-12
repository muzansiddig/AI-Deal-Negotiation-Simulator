from enum import StrEnum


class Role(StrEnum):
    OWNER = "OWNER"
    ADMIN = "ADMIN"
    MANAGER = "MANAGER"
    SALES_AGENT = "SALES_AGENT"
    SUPPORT_AGENT = "SUPPORT_AGENT"
    VIEWER = "VIEWER"


class Permission(StrEnum):
    ORG_READ = "org:read"
    ORG_UPDATE = "org:update"
    MEMBER_READ = "member:read"
    MEMBER_INVITE = "member:invite"
    MEMBER_MANAGE = "member:manage"
    POLICY_READ = "policy:read"
    POLICY_UPDATE = "policy:update"
    AUDIT_READ = "audit:read"
    CONVERSATION_READ = "conversation:read"
    CONVERSATION_WRITE = "conversation:write"
    DEAL_READ = "deal:read"
    DEAL_WRITE = "deal:write"
    NEGOTIATION_EXECUTE = "negotiation:execute"
    APPROVAL_DECIDE = "approval:decide"
    CHANNEL_MANAGE = "channel:manage"
    KB_MANAGE = "kb:manage"


ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.OWNER: frozenset(Permission),
    Role.ADMIN: frozenset(Permission) - frozenset(),
    Role.MANAGER: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBER_READ,
            Permission.MEMBER_INVITE,
            Permission.POLICY_READ,
            Permission.POLICY_UPDATE,
            Permission.AUDIT_READ,
            Permission.CONVERSATION_READ,
            Permission.CONVERSATION_WRITE,
            Permission.DEAL_READ,
            Permission.DEAL_WRITE,
            Permission.NEGOTIATION_EXECUTE,
            Permission.APPROVAL_DECIDE,
            Permission.KB_MANAGE,
        }
    ),
    Role.SALES_AGENT: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBER_READ,
            Permission.POLICY_READ,
            Permission.CONVERSATION_READ,
            Permission.CONVERSATION_WRITE,
            Permission.DEAL_READ,
            Permission.DEAL_WRITE,
            Permission.NEGOTIATION_EXECUTE,
        }
    ),
    Role.SUPPORT_AGENT: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBER_READ,
            Permission.POLICY_READ,
            Permission.CONVERSATION_READ,
            Permission.CONVERSATION_WRITE,
            Permission.DEAL_READ,
        }
    ),
    Role.VIEWER: frozenset(
        {
            Permission.ORG_READ,
            Permission.MEMBER_READ,
            Permission.POLICY_READ,
            Permission.CONVERSATION_READ,
            Permission.DEAL_READ,
        }
    ),
}

ROLE_RANK: dict[Role, int] = {
    Role.OWNER: 60,
    Role.ADMIN: 50,
    Role.MANAGER: 40,
    Role.SALES_AGENT: 30,
    Role.SUPPORT_AGENT: 20,
    Role.VIEWER: 10,
}


def has_permission(role: Role | str, permission: Permission) -> bool:
    try:
        resolved = Role(role)
    except ValueError:
        return False
    return permission in ROLE_PERMISSIONS[resolved]


def can_assign_role(actor_role: Role | str, target_role: Role | str) -> bool:
    actor = Role(actor_role)
    target = Role(target_role)
    if actor == Role.OWNER:
        return True
    if target == Role.OWNER:
        return False
    return ROLE_RANK[actor] > ROLE_RANK[target]
