# agent.py - Production-Ready GenAI Agent Client

import asyncio
import os
import json
import logging
from typing import List, Optional

import requests
from dotenv import load_dotenv

# Import Agent SDK components
from agents import Agent, Runner, function_tool, trace

# Import the Ticket model from the server module for validation
from server import Ticket

# --- 1. Configuration & Setup ---

load_dotenv(override=True)

# Production Best Practice: Load URL from Env, default to local
API_BASE_URL = os.getenv("TICKET_API_URL", "http://localhost:8000")

# --- AZURE OPENAI CONFIGURATION ---
# Force the underlying OpenAI SDK to use Azure settings globally.
# The 'agents' SDK inherits these environment variables automatically.
os.environ["OPENAI_API_TYPE"] = "azure"
os.environ["OPENAI_API_VERSION"] = os.getenv("AZURE_OPENAI_API_VERSION")
os.environ["AZURE_OPENAI_ENDPOINT"] = os.getenv("AZURE_OPENAI_ENDPOINT")
os.environ["AZURE_OPENAI_API_KEY"] = os.getenv("AZURE_OPENAI_API_KEY")
# ----------------------------------

# Configure Logging
# We use INFO level for general visibility but silence noisy 3rd party libraries.
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

for logger_name in ["httpx", "httpcore", "openai"]:
    logging.getLogger(logger_name).setLevel(logging.WARNING)

logger = logging.getLogger("TicketingAgent")


# --- 2. Internal Service Client (HTTP Layer) ---

def _handle_request_error(e: Exception, url: str) -> None:
    """
    Centralized error handler for HTTP requests.
    
    Logs errors with appropriate severity levels (DEBUG for expected business logic rejections,
    ERROR for actual system failures) and re-raises them for the Agent to handle.

    Args:
        e (Exception): The caught exception.
        url (str): The URL endpoint that was called.

    Raises:
        Exception: Re-raises a simplified error message for the Agent logic.
    """
    if isinstance(e, requests.exceptions.HTTPError):
        status = e.response.status_code
        error_text = e.response.text
        
        # Business Logic Errors (404 Not Found / 422 Unprocessable Entity) are expected 
        # behaviors in a ticketing system. We log these as DEBUG to keep production logs clean.
        if status in [404, 422]:
            logger.debug(f"API Rejection ({status}): {error_text}")
        else:
            # 500s or other unexpected codes are real system errors.
            logger.error(f"API Error {status}: {error_text}")
            
        raise Exception(f"API Error {status}: {error_text}")
    else:
        # Network/Connection errors are critical.
        logger.error(f"Connection Error to {url}: {str(e)}")
        raise Exception(f"Connection Error: {str(e)}")


def _create_ticket(title: str, description: str = "No description provided") -> Ticket:
    """
    Send a POST request to create a new ticket.

    Args:
        title (str): The summary title of the issue.
        description (str): Detailed description of the issue.

    Returns:
        Ticket: The newly created Ticket object from the server.

    Raises:
        Exception: If the API call fails (propagated from _handle_request_error).
    """
    payload = {"title": title, "description": description}
    url = f"{API_BASE_URL}/tickets"
    try:
        response = requests.post(url, json=payload)
        response.raise_for_status()
        return Ticket.model_validate(response.json())
    except Exception as e:
        _handle_request_error(e, url)


def _get_all_tickets(status: str = None, resolution: str = None, title: str = None) -> List[Ticket]:
    """
    Send a GET request to list tickets with optional filters.

    Args:
        status (str, optional): Filter by workflow status (e.g. 'New').
        resolution (str, optional): Filter by lifecycle resolution (e.g. 'OPEN').
        title (str, optional): Filter by partial title match.

    Returns:
        List[Ticket]: A list of matching Ticket objects.
    """
    params = {k: v for k, v in {"status": status, "resolution": resolution, "title": title}.items() if v}
    url = f"{API_BASE_URL}/tickets"
    try:
        response = requests.get(url, params=params)
        response.raise_for_status()
        return [Ticket.model_validate(t) for t in response.json()]
    except Exception as e:
        _handle_request_error(e, url)


def _get_ticket_details(ticket_id: str) -> Ticket:
    """
    Send a GET request to retrieve a single ticket by ID.

    Args:
        ticket_id (str): The unique UUID of the ticket.

    Returns:
        Ticket: The requested Ticket object.
    """
    url = f"{API_BASE_URL}/tickets/{ticket_id}"
    try:
        response = requests.get(url)
        response.raise_for_status()
        return Ticket.model_validate(response.json())
    except Exception as e:
        _handle_request_error(e, url)


def _update_ticket(
    ticket_id: str, 
    status: str = None, 
    resolution: str = None, 
    title: str = None, 
    description: str = None, 
    comment: str = None
) -> Ticket:
    """
    Send a PATCH request to update specific fields of a ticket.

    Args:
        ticket_id (str): The unique UUID of the ticket.
        status (str, optional): New workflow status.
        resolution (str, optional): New lifecycle resolution.
        title (str, optional): Update the title.
        description (str, optional): Update the description.
        comment (str, optional): A new comment to append (mandatory if Resolving).

    Returns:
        Ticket: The updated Ticket object.

    Raises:
        ValueError: If no fields are provided for update.
    """
    update_data = {k: v for k, v in {
        "status": status, "resolution": resolution, "title": title, "description": description
    }.items() if v}
    
    if comment:
        update_data["comments"] = [comment]

    if not update_data:
        raise ValueError("At least one field must be provided to update the ticket.")

    url = f"{API_BASE_URL}/tickets/{ticket_id}"
    try:
        response = requests.patch(url, json=update_data)
        # Edge case safety: requests doesn't always raise on 4xx automatically without this
        response.raise_for_status()
        return Ticket.model_validate(response.json())
    except Exception as e:
        # If response exists but status is bad, ensure exception carries the response
        if 'response' in locals() and not response.ok:
            e = requests.exceptions.HTTPError(response=response)
        _handle_request_error(e, url)


def _delete_ticket(ticket_id: str) -> dict:
    """
    Send a DELETE request to remove a ticket.

    Args:
        ticket_id (str): The unique UUID of the ticket.

    Returns:
        dict: A success confirmation message.
    """
    url = f"{API_BASE_URL}/tickets/{ticket_id}"
    try:
        response = requests.delete(url)
        if response.status_code == 204:
            return {"success": True}
        response.raise_for_status()
        return {"success": True}
    except Exception as e:
        _handle_request_error(e, url)


# --- 3. Agent Tools (LLM Interface) ---

@function_tool
def create_ticket(title: str, description: str = None) -> dict:
    """
    Create a new ticket. Status will be auto-set to New.

    Args:
        title (str): Summary of the issue.
        description (str, optional): Detailed description.

    Returns:
        dict: Serialized Ticket data or error info.
    """
    try:
        t = _create_ticket(title, description or "Created by Agent")
        return t.model_dump()
    except Exception as e:
        return {"error": str(e)}


@function_tool
def get_all_tickets(status: str = None, resolution: str = None) -> dict:
    """
    Retrieve a list of tickets, optionally filtered by status or resolution.
    
    Args:
        status (str, optional): The workflow status to filter by (e.g., 'New').
        resolution (str, optional): The lifecycle resolution to filter by (e.g., 'OPEN').

    Returns:
        dict: A dictionary containing the count and list of matching tickets.
    """

    try:
        tickets = _get_all_tickets(status=status, resolution=resolution)
        return {"count": len(tickets), "tickets": [t.model_dump() for t in tickets]}
    except Exception as e:
        return {"error": str(e)}


@function_tool
def get_ticket_details(ticket_id: str) -> dict:
    """
    Get full details for a specific ticket ID.

    Args:
        ticket_id (str): UUID of the ticket.
    """
    try:
        return _get_ticket_details(ticket_id).model_dump()
    except Exception as e:
        return {"error": str(e)}


@function_tool
def update_ticket(
    ticket_id: str, 
    status: str = None, 
    resolution: str = None, 
    comment: str = None
) -> dict:
    """
    Update a ticket.
    
    IMPORTANT: If setting resolution='RESOLVED', you MUST provide a 'comment'.

    Args:
        ticket_id (str): UUID of the ticket.
        status (str, optional): New status.
        resolution (str, optional): New resolution.
        comment (str, optional): Note for the update.
    """
    try:
        t = _update_ticket(ticket_id, status, resolution, comment=comment)
        return t.model_dump()
    except Exception as e:
        return {"error": str(e)}


@function_tool
def delete_ticket(ticket_id: str) -> dict:
    """
    Delete a ticket by ID.

    Args:
        ticket_id (str): UUID of the ticket.
    """
    try:
        return _delete_ticket(ticket_id)
    except Exception as e:
        return {"error": str(e)}


# --- 4. Agent Definition ---

agent = Agent(
    name="TicketingAgent",
    model="gpt-4o-mini", # Matches Azure Deployment Name
    tools=[create_ticket, get_all_tickets, get_ticket_details, update_ticket, delete_ticket],
    instructions=(
        """You are a helpful Support Ticket Assistant.
        
        SYSTEM RULES:
        - Ticket 'Status' (Workflow): New, Assigned, In Progress, Pending, Completed, Archived.
        - Ticket 'Resolution' (Lifecycle): OPEN, RESOLVED, CLOSED.
        
        OUTPUT RULES:
        - When retrieving or updating a ticket, ALWAYS display ALL fields:
          ID, Title, Description, Status, Resolution, Created, Updated, and Comments.
        - If 'Updated' is null, say "Not updated yet".
        - Format ALL dates as 'YYYY-MM-DD HH:MM UTC'.
        - When the user asks to "list tickets" or "show tickets", call 'get_all_tickets' with NO arguments (None) unless they specifically ask for a filter (e.g. "show open tickets").
        
        ERROR HANDLING RULES:
        1. 404 Not Found: "Ticket [ID] does not exist."
        2. 422 Invalid Status: "Status '[STATUS]' is invalid. Valid options are: New, Assigned, In Progress, Pending, Completed, Archived."
        3. 422 Invalid Resolution: "Resolution '[RESOLUTION]' is invalid. Valid options are: OPEN, RESOLVED, CLOSED."
        4. 422 Missing Comment: "ERROR: You cannot resolve a ticket without a resolution note. Please provide the text for the mandatory comment field."
        """
    ),
)


# --- 5. Orchestration / Demo ---

async def demo():
    print("\n" + "=" * 60)
    print("RUNNING DEMO SCENARIOS")
    print("=" * 60)

    # 1. Create
    print("Step 1: 'Create a new ticket about a keyboard not working.'")
    valid_id = None # We will capture the ID here
    
    with trace("Create ticket"):
        result = await Runner.run(agent, "Create a new ticket about a keyboard not working")
        print(f"Agent: {result.final_output}\n")
        
        # Hack: Extract the ID from the text (since Runner doesn't give us the tool output easily)
        # Better Way: Just fetch the latest ticket from the API directly to ensure we have a valid one.
        try:
            # Get the most recently created ticket
            all_t = _get_all_tickets()
            if all_t:
                # Sort by creation time descending to get the one we just made
                valid_id = sorted(all_t, key=lambda x: x.created, reverse=True)[0].id
        except Exception:
            pass

    if not valid_id:
         # Fallback
         t = _create_ticket("Fallback Ticket")
         valid_id = t.id
         print(f"(Using Fallback ID: {valid_id})")

    # 2. Retrieve Open
    print(f"Step 2: 'Retrieve all open tickets.' (Verifying creation of {valid_id})")
    with trace("Retrieve open"):
        result = await Runner.run(agent, "Retrieve all open tickets")
        print(f"Agent: {result.final_output}\n")

    # 3. Get Details
    print(f"Step 3: 'Get details for ticket {valid_id}.'")
    with trace("Get details"):
        result = await Runner.run(agent, f"Get details for ticket {valid_id}")
        print(f"Agent: {result.final_output}\n")

    # 4. Invalid Status
    print(f"Step 4: \"Update ticket {valid_id} to have the status 'PROGRESS'.\"")
    with trace("Invalid Status"):
        result = await Runner.run(agent, f"Update ticket {valid_id} to have the status 'PROGRESS'")
        print(f"Agent: {result.final_output}\n")

    # 5. Valid Resolution
    print(f"Step 5: \"Update ticket {valid_id} to be RESOLVED, adding comment.\"")
    with trace("Valid Resolution"):
        result = await Runner.run(agent, f"Update ticket {valid_id} to be RESOLVED, adding comment 'Replaced faulty cable'")
        print(f"Agent: {result.final_output}\n")

    # 6. Non-Existent ID
    print("Step 6: \"Update ticket nonexistent-id to 'CLOSED'.\"")
    with trace("Non-existent ID"):
        result = await Runner.run(agent, "Update ticket nonexistent-id to 'CLOSED'")
        print(f"Agent: {result.final_output}\n")

    print("=" * 60)


# --- 6. Main Application Loop ---

async def main():
    """
    Main CLI loop. Handles user input and manages conversation history state.
    Uses 'Prompt Stuffing' pattern to maintain context across turns.
    """
    print("Ticketing Agent CLI (OpenAI Agents SDK - Azure Backend)")
    print("Type 'demo' to run scenarios, 'exit' to quit\n")

    # Memory Management: List-based history buffer
    history_buffer = [] 
    MAX_TURNS = 10

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if user_input.lower() in ["exit", "quit"]:
            break
        if user_input.lower() == "demo":
            await demo()
            continue
        if not user_input:
            continue

        # 1. Manage Memory Size (Truncation)
        if len(history_buffer) > MAX_TURNS:
            history_buffer = history_buffer[-MAX_TURNS:]

        # 2. Construct Context-Aware Prompt
        full_prompt = user_input
        context_str = "\n".join(history_buffer)
        if context_str:
            full_prompt = (
                f"HISTORY:\n{context_str}\n\n"
                f"NEW REQUEST: {user_input}\n"
                f"(Answer the request using the history context)"
            )

        # 3. Execute Agent
        with trace("User processing"):
            result = await Runner.run(agent, full_prompt)
            
            print(f"Agent: {result.final_output}\n")
            
            # 4. Update Memory
            history_buffer.append(f"User: {user_input}")
            history_buffer.append(f"Agent: {result.final_output}")


if __name__ == "__main__":
    asyncio.run(main())
