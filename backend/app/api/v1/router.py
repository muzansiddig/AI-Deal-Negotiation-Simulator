from fastapi import APIRouter

from app.api.v1 import (
    analytics,
    approvals,
    audit,
    auth,
    channels,
    conversations,
    customers,
    deals,
    demo,
    knowledge,
    leads,
    mcp,
    members,
    negotiations,
    organizations,
)

api_router = APIRouter()
api_router.include_router(demo.router)
api_router.include_router(auth.router)
api_router.include_router(organizations.router)
api_router.include_router(members.router)
api_router.include_router(audit.router)
api_router.include_router(customers.router)
api_router.include_router(conversations.router)
api_router.include_router(leads.router)
api_router.include_router(deals.router)
api_router.include_router(negotiations.router)
api_router.include_router(knowledge.router)
api_router.include_router(approvals.router)
api_router.include_router(channels.router)
api_router.include_router(analytics.router)
api_router.include_router(mcp.router)
