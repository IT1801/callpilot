from fastapi import APIRouter, HTTPException
from sqlalchemy import Engine
from sqlmodel import Session

from callpilot.access.tickets import TicketStore
from callpilot.banking import accounts
from callpilot.config import Settings
from callpilot.conversation.masking import mask_phone
from callpilot.dashboard.schemas import DemoConfig, DemoCustomer, TicketOut, TicketRequest


def build_demo_router(engine: Engine, tickets: TicketStore, settings: Settings) -> APIRouter:
    router = APIRouter(prefix="/api/demo", tags=["demo"])

    @router.get("/config", response_model=DemoConfig)
    def demo_config() -> DemoConfig:
        return DemoConfig(
            fake_providers=settings.provider_mode == "fake",
            dev_outbox=settings.dev_outbox_enabled,
        )

    @router.get("/customers", response_model=list[DemoCustomer])
    def list_demo_customers() -> list[DemoCustomer]:
        with Session(engine) as db:
            return [
                DemoCustomer(
                    id=customer.id, name=customer.name, masked_phone=mask_phone(customer.phone)
                )
                for customer in accounts.list_customers(db)
            ]

    @router.post("/tickets", response_model=TicketOut)
    def issue_call_ticket(body: TicketRequest) -> TicketOut:
        with Session(engine) as db:
            if accounts.find_customer(db, body.customer_id) is None:
                raise HTTPException(status_code=404, detail="Customer not found.")
        return TicketOut(ticket=tickets.issue(body.customer_id))

    return router
