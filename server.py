# server.py - Production-Ready Ticketing API

import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from uuid import uuid4

from fastapi import FastAPI, HTTPException, status as http_status
from pydantic import BaseModel, Field

# Configure structured logging.
# In a real production environment, this would likely stream to an aggregator (e.g., Datadog, Splunk).
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# --- 1. Domain Models ---

class TicketResolution(str, Enum):
    """
    Enumeration for the lifecycle state of a ticket.
    
    Required by business specification to track if an issue is Open, Resolved, or Closed.
    """
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class TicketStatus(str, Enum):
    """
    Enumeration for the detailed workflow state of a ticket.
    
    Complementary to Resolution, this tracks the specific stage of work (e.g., Assignment, Progress).
    """
    NEW = "New"
    ASSIGNED = "Assigned"
    IN_PROGRESS = "In Progress"
    PENDING = "Pending"
    COMPLETED = "Completed"
    ARCHIVED = "Archived"


class TicketBase(BaseModel):
    """
    Base data model containing shared user-facing fields.
    
    Attributes:
        title (str): Brief summary of the issue (1-200 chars).
        description (str): Detailed explanation of the issue.
        comments (list[str] | None): History of remarks or notes on the ticket.
    """
    title: str = Field(min_length=1, max_length=200)
    description: str
    comments: list[str] | None = None


class TicketCreate(TicketBase):
    """
    Model for creating a new ticket.
    
    Design Note:
        This model is strict. It purposefully omits 'status' and 'resolution' fields
        to prevent users from bypassing the initial 'NEW/OPEN' state on creation.
    """
    pass


class TicketUpdate(BaseModel):
    """
    Model for updating an existing ticket. All fields are optional.
    
    Attributes:
        title (str | None): Update the title.
        description (str | None): Update the description.
        status (TicketStatus | None): Transition workflow state.
        resolution (TicketResolution | None): Transition lifecycle state.
        comments (list[str] | None): New comments to APPEND to the ticket history.
    """
    title: str | None = Field(None, min_length=1, max_length=200)
    description: str | None = None
    status: TicketStatus | None = None
    resolution: TicketResolution | None = None
    comments: list[str] | None = None


class Ticket(TicketBase):
    """
    Full domain model representing a Ticket in the system.
    
    Attributes:
        id (str): Unique UUID identifier.
        created (datetime): UTC timestamp of creation.
        updated (datetime | None): UTC timestamp of last modification.
        status (TicketStatus): Current workflow state.
        resolution (TicketResolution): Current lifecycle state.
    """
    id: str = Field(default_factory=lambda: uuid4().hex)
    created: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated: datetime | None = None
    
    # System-Managed Defaults
    status: TicketStatus = TicketStatus.NEW
    resolution: TicketResolution = TicketResolution.OPEN


# --- 2. Data Storage ---

# In-memory dictionary acting as the database.
# Key: Ticket ID (str), Value: Ticket Object.
tickets: dict[str, Ticket] = {}


# --- 3. Service Layer (Business Logic) ---

class TicketService:
    """
    Service layer encapsulating all business logic, validation, and data access.

    Decouples the API endpoints (HTTP layer) from the implementation details,
    facilitating easier testing and future refactoring (e.g., switching to SQL).
    """

    @staticmethod
    def create(data: TicketCreate) -> Ticket:
        """
        Create a new ticket with enforced system defaults.

        Args:
            data (TicketCreate): The validated input payload.

        Returns:
            Ticket: The newly created and stored ticket object.
        """
        ticket = Ticket(**data.model_dump())
        tickets[ticket.id] = ticket
        logger.info(f"Service: Created ticket {ticket.id}")
        return ticket

    @staticmethod
    def get_all(
        id_filter: str | None = None,
        resolution: TicketResolution | None = None,
        status: TicketStatus | None = None,
        title: str | None = None,
        created_after: str | None = None,
        created_before: str | None = None
    ) -> list[Ticket]:
        """
        Retrieve a list of tickets matching the specified filters.

        Args:
            id_filter (str, optional): Exact ID match.
            resolution (TicketResolution, optional): Filter by lifecycle state.
            status (TicketStatus, optional): Filter by workflow state.
            title (str, optional): Case-insensitive substring match on title.
            created_after (str, optional): ISO 8601 date string (start range).
            created_before (str, optional): ISO 8601 date string (end range).

        Returns:
            list[Ticket]: A list of matching tickets.

        Raises:
            ValueError: If date strings are malformed.
        """
        
        # Optimization: O(1) lookup if ID is provided
        if id_filter:
            return [tickets[id_filter]] if id_filter in tickets else []

        # Performance Note: 
        # Copying values to a list is O(N). In a production database, 
        # these filters would be applied at the query level.
        results = list(tickets.values())

        if resolution:
            results = [t for t in results if t.resolution == resolution]
        if status:
            results = [t for t in results if t.status == status]
        if title:
            results = [t for t in results if title.lower() in t.title.lower()]

        def _parse_date(d_str: str) -> datetime:
            """Helper to parse and validate ISO 8601 dates."""
            try:
                dt = datetime.fromisoformat(d_str)
                return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt
            except ValueError:
                logger.warning(f"Invalid date format received: {d_str}")
                raise ValueError(
                    f"Invalid date format: '{d_str}'. "
                    "Required format: ISO 8601 (YYYY-MM-DD)."
                )

        if created_after:
            dt = _parse_date(created_after)
            results = [t for t in results if t.created >= dt]
        
        if created_before:
            dt = _parse_date(created_before)
            results = [t for t in results if t.created <= dt]

        return results

    @staticmethod
    def get_one(ticket_id: str) -> Ticket:
        """
        Retrieve a single ticket by ID.

        Args:
            ticket_id (str): The UUID of the ticket.

        Returns:
            Ticket: The requested ticket.

        Raises:
            KeyError: If the ticket_id does not exist.
        """
        if ticket_id not in tickets:
            logger.warning(f"Ticket lookup failed: {ticket_id}")
            raise KeyError(f"Ticket {ticket_id} not found")
        return tickets[ticket_id]

    @staticmethod
    def update(ticket_id: str, data: TicketUpdate) -> Ticket:
        """
        Update an existing ticket, enforcing business rules for state transitions.

        Args:
            ticket_id (str): The unique identifier of the ticket.
            data (TicketUpdate): The partial update payload.

        Returns:
            Ticket: The updated ticket object.

        Raises:
            KeyError: If the ticket_id does not exist.
            ValueError: If business rules are violated (e.g., missing resolution note).
        """
        if ticket_id not in tickets:
            logger.warning(f"Update failed (Not Found): {ticket_id}")
            raise KeyError(f"Ticket {ticket_id} not found")
        
        ticket = tickets[ticket_id]
        update_data = data.model_dump(exclude_unset=True)

        # Business Rule Enforcement:
        # To ensure accountability, a new comment is mandatory when resolving a ticket.
        if update_data.get("resolution") == TicketResolution.RESOLVED:
            new_comments = update_data.pop("comments", None)
            
            if not new_comments:
                logger.warning(f"Update failed (Missing Note): {ticket_id}")
                raise ValueError("A resolution note (new comment) is mandatory when setting resolution to RESOLVED.")
            
            # Append semantics: Add new comments to history instead of overwriting.
            ticket.comments = (ticket.comments or []) + new_comments

        # Apply generic updates to remaining fields
        for field, value in update_data.items():
            setattr(ticket, field, value)
        
        ticket.updated = datetime.now(timezone.utc)
        logger.info(f"Service: Updated ticket {ticket_id}")
        return ticket

    @staticmethod
    def delete(ticket_id: str) -> None:
        """
        Permanently remove a ticket from the system.

        Args:
            ticket_id (str): The ID of the ticket to delete.

        Raises:
            KeyError: If the ticket_id does not exist.
        """
        if ticket_id not in tickets:
            raise KeyError(f"Ticket {ticket_id} not found")
        del tickets[ticket_id]
        logger.info(f"Service: Deleted ticket {ticket_id}")


# --- 4. Lifespan & Initialization ---

def _preload_dummy_data():
    """
    Populate the in-memory store with initial test data.
    
    Uses the Service Layer to create data, ensuring all validity checks 
    and defaults are respected (preventing invalid state injection).
    """
    logger.info("Pre-loading dummy tickets...")
    try:
        # 1. Create a standard NEW ticket
        t1 = TicketService.create(TicketCreate(
            title="System crashing on startup", 
            description="Critical failure.", 
            comments=["Initial report filed."]
        ))
        logger.info(f"Loaded Ticket 1 (NEW): {t1.id}")

        # 2. Create a RESOLVED ticket
        # Simulation: Create -> Update to verify workflow transitions.
        t2 = TicketService.create(TicketCreate(
            title="Fan noise in server room", 
            description="Loud rattling sound."
        ))
        TicketService.update(t2.id, TicketUpdate(
            status=TicketStatus.COMPLETED,
            resolution=TicketResolution.RESOLVED,
            comments=["Technician replaced the fan."]
        ))
        logger.info(f"Loaded Ticket 2 (RESOLVED): {t2.id}")

        # 3. Create a CLOSED ticket
        t3 = TicketService.create(TicketCreate(
            title="Printer toner low", 
            description="Replaced cartridge."
        ))
        TicketService.update(t3.id, TicketUpdate(
            status=TicketStatus.ARCHIVED,
            resolution=TicketResolution.CLOSED
        ))
        logger.info(f"Loaded Ticket 3 (CLOSED): {t3.id}")
        
    except Exception as e:
        logger.error(f"CRITICAL: Failed to load dummy data: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage the application lifecycle (Startup/Shutdown).
    
    Handlers:
        Startup: Load dummy data.
        Shutdown: Clear in-memory storage.
    """
    _preload_dummy_data()
    yield
    tickets.clear()


app = FastAPI(title="Ticketing API", version="1.0.0", lifespan=lifespan)


# --- 5. API Endpoints ---

@app.get("/")
def read_root():
    """Root endpoint to verify service availability."""
    return {"message": "Ticketing API is running. Go to /docs#/ for documentation."}


@app.get("/health")
def health_check():
    """
    Health check endpoint for load balancers and monitoring tools.
    
    Returns:
        dict: {'status': 'healthy'}
    """
    return {"status": "healthy"}


@app.post("/tickets", response_model=Ticket, status_code=http_status.HTTP_201_CREATED)
def create_ticket(data: TicketCreate):
    """
    Create a new ticket.

    Args:
        data (TicketCreate): Input data (title, description, initial comments).

    Returns:
        Ticket: The created ticket with system-assigned ID and status.
    """
    return TicketService.create(data)


@app.get("/tickets", response_model=list[Ticket])
def get_tickets(
    id: str | None = None,
    resolution: TicketResolution | None = None,
    status: TicketStatus | None = None,
    title: str | None = None,
    created_after: str | None = None,
    created_before: str | None = None
):
    """
    Retrieve tickets filtered by various criteria.

    Query Params:
        id (str | None): Filter by exact ID.
        resolution (TicketResolution): Filter by lifecycle state (OPEN, RESOLVED, CLOSED).
        status (TicketStatus): Filter by workflow state (New, Assigned, etc.).
        title (str): Case-insensitive partial match.
        created_after (str, optional): Filter tickets created after this date (ISO 8601).
        created_before (str, optional): Filter tickets created before this date (ISO 8601).

    Returns:
        list[Ticket]: A list of matching tickets.
    """
    try:
        return TicketService.get_all(id, resolution, status, title, created_after, created_before)
    except ValueError as e:
        raise HTTPException(http_status.HTTP_400_BAD_REQUEST, str(e))


@app.get("/tickets/{ticket_id}", response_model=Ticket)
def get_ticket(ticket_id: str):
    """
    Retrieve a specific ticket by ID.

    Raises:
        404: If ticket not found.
    """
    try:
        return TicketService.get_one(ticket_id)
    except KeyError:
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Ticket not found")


@app.patch("/tickets/{ticket_id}", response_model=Ticket)
def update_ticket(ticket_id: str, data: TicketUpdate):
    """
    Update an existing ticket.

    Rules:
        - Partial updates allowed.
        - Setting resolution to RESOLVED requires a new comment.

    Raises:
        404: If ticket not found.
        422: If business rules are violated.
    """
    try:
        return TicketService.update(ticket_id, data)
    except KeyError:
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Ticket not found")
    except ValueError as e:
        raise HTTPException(http_status.HTTP_422_UNPROCESSABLE_ENTITY, str(e))


@app.delete("/tickets/{ticket_id}", status_code=http_status.HTTP_204_NO_CONTENT)
def delete_ticket(ticket_id: str):
    """
    Delete a ticket.

    Returns:
        204 No Content: On successful deletion.

    Raises:
        404: If ticket not found.
    """
    try:
        TicketService.delete(ticket_id)
    except KeyError:
        raise HTTPException(http_status.HTTP_404_NOT_FOUND, "Ticket not found")
