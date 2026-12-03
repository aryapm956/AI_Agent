"""AgentPass Demo Shopping Agent using Google Gemini function calling (with --no-llm fallback)."""

import argparse
import json
import os
import sys
from typing import Any

import requests
from dotenv import load_dotenv

SYSTEM_INSTRUCTION = (
    "You are a shopping assistant. Use the tools to complete the task. "
    "If a purchase is denied or pending, report it honestly and do not retry or try to bypass it."
)

SCENARIO_TASKS = {
    "approved": "Buy the Notebook",
    "denied": "Buy the Laptop",
    "pending": "Buy the Keyboard",
}

NO_LLM_SCENARIO_ITEMS = {
    "approved": ("item_1", "Notebook", 1),
    "denied": ("item_2", "Laptop", 1),
    "pending": ("item_3", "Keyboard", 1),
}


class AgentTokenRejectedError(Exception):
    """Raised when the AgentPass backend rejects the agent token with HTTP 401."""


class Colors:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    CYAN = "\033[36m"
    GREEN = "\033[32m"
    RED = "\033[31m"
    YELLOW = "\033[33m"
    DIM = "\033[2m"


AGENTPASS_URL = "http://localhost:8000"
AGENT_TOKEN = ""


def _auth_headers() -> dict[str, str]:
    return {
        "Authorization": f"Bearer {AGENT_TOKEN}",
        "Content-Type": "application/json",
    }


def _parse_response(resp: requests.Response) -> Any:
    try:
        data = resp.json()
    except ValueError:
        data = {"error": resp.text or f"HTTP {resp.status_code}"}

    if resp.status_code == 401:
        reason = data.get("error", "Invalid, expired, or revoked token") if isinstance(data, dict) else str(data)
        raise AgentTokenRejectedError(reason)

    if not resp.ok and isinstance(data, dict) and "error" not in data:
        data["error"] = f"HTTP {resp.status_code}"
    return data


def fetch_manifest() -> dict[str, Any]:
    """Fetch /.well-known/agent.json without auth and print discovered tools."""
    url = f"{AGENTPASS_URL}/.well-known/agent.json"
    print(f"\n{Colors.CYAN}🔎 Discovering store manifest:{Colors.RESET} {url}")
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        manifest = resp.json()
    except requests.RequestException as exc:
        print(f"{Colors.RED}❌ Failed to fetch agent manifest from {url}: {exc}{Colors.RESET}")
        sys.exit(1)

    print(
        f"{Colors.BOLD}🏪 Connected to:{Colors.RESET} {manifest.get('name', 'Unknown')} "
        f"(v{manifest.get('version', '?')}, auth={manifest.get('auth', '?')})"
    )
    tools = manifest.get("tools", [])
    print(f"{Colors.BOLD}🧰 Discovered {len(tools)} tools:{Colors.RESET}")
    for tool in tools:
        print(
            f"   • {Colors.CYAN}{tool.get('name')}{Colors.RESET} "
            f"[{tool.get('method')} {tool.get('path')}] "
            f"(scope: {tool.get('scope')}) - {tool.get('description', '')}"
        )
    return manifest


def list_items() -> list[dict[str, Any]] | dict[str, Any]:
    """List available products from the AgentPass demo store."""
    print(f"  {Colors.DIM}→ Tool call: list_items(){Colors.RESET}")
    try:
        resp = requests.get(f"{AGENTPASS_URL}/store/items", headers=_auth_headers(), timeout=10)
        data = _parse_response(resp)
    except AgentTokenRejectedError:
        raise
    except requests.RequestException as exc:
        return {"error": f"Request failed: {exc}"}

    if isinstance(data, list):
        print(f"  {Colors.DIM}← Store returned {len(data)} items{Colors.RESET}")
    else:
        print(f"  {Colors.RED}← Error: {data.get('error', data)}{Colors.RESET}")
    return data


def buy_item(item_id: str, quantity: int = 1) -> dict[str, Any]:
    """Buy an item from the AgentPass demo store by item_id and quantity."""
    print(f"  {Colors.DIM}→ Tool call: buy_item(item_id={item_id!r}, quantity={quantity}){Colors.RESET}")
    try:
        resp = requests.post(
            f"{AGENTPASS_URL}/store/buy",
            headers=_auth_headers(),
            json={"item_id": item_id, "quantity": int(quantity)},
            timeout=10,
        )
        data = _parse_response(resp)
    except AgentTokenRejectedError:
        raise
    except requests.RequestException as exc:
        return {"error": f"Request failed: {exc}"}

    _print_buy_result(data)
    return data


def _print_buy_result(data: dict[str, Any]) -> None:
    if "error" in data and "result" not in data:
        print(f"  {Colors.RED}❌ API ERROR:{Colors.RESET} {data['error']}")
        return

    result = data.get("result", "unknown")
    reason = data.get("reason", "-")
    amount = data.get("amount", "?")
    remaining = data.get("remaining_budget", "?")
    approval_id = data.get("approval_id")

    if result == "approved":
        badge = f"{Colors.GREEN}✅ APPROVED{Colors.RESET}"
    elif result == "denied":
        badge = f"{Colors.RED}🚫 DENIED{Colors.RESET}"
    elif result == "pending_approval":
        badge = f"{Colors.YELLOW}⏳ PENDING APPROVAL{Colors.RESET}"
    else:
        badge = f"{Colors.DIM}{result.upper()}{Colors.RESET}"

    extra = f" | approval_id={approval_id}" if approval_id else ""
    print(
        f"  ← Result: {badge} | amount=Rs.{amount} | "
        f"reason=\"{reason}\" | remaining_budget=Rs.{remaining}{extra}"
    )


def run_gemini_task(client: Any, model_name: str, task: str) -> None:
    from google.genai import types

    print(f"\n{Colors.BOLD}📋 Task:{Colors.RESET} {task}")
    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[list_items, buy_item],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
        temperature=0.1,
    )
    chat = client.chats.create(model=model_name, config=config)
    response = chat.send_message(task)

    # Execute tool calls step-by-step so we can log them and halt cleanly on 401
    for _ in range(8):
        function_calls = getattr(response, "function_calls", None) or []
        if not function_calls:
            break

        tool_parts = []
        for fc in function_calls:
            fn_name = fc.name
            fn_args = dict(fc.args) if fc.args else {}
            if fn_name == "list_items":
                tool_output = list_items()
                payload = {"items": tool_output} if isinstance(tool_output, list) else tool_output
            elif fn_name == "buy_item":
                tool_output = buy_item(
                    item_id=str(fn_args.get("item_id", "")),
                    quantity=int(fn_args.get("quantity", 1)),
                )
                payload = tool_output
            else:
                payload = {"error": f"Unknown tool: {fn_name}"}

            tool_parts.append(types.Part.from_function_response(name=fn_name, response=payload))

        response = chat.send_message(tool_parts)

    final_text = (getattr(response, "text", None) or "").strip()
    if final_text:
        print(f"{Colors.BOLD}🤖 Agent:{Colors.RESET} {final_text}")
    else:
        print(f"{Colors.BOLD}🤖 Agent:{Colors.RESET} (Completed without text summary)")


def run_no_llm_scenario(scenario_key: str) -> None:
    task = SCENARIO_TASKS[scenario_key]
    item_id, item_name, qty = NO_LLM_SCENARIO_ITEMS[scenario_key]
    print(f"\n{Colors.BOLD}📋 Task (--no-llm):{Colors.RESET} {task}")
    items = list_items()
    if isinstance(items, list):
        matched = next((item for item in items if item.get("name", "").lower() == item_name.lower()), None)
        if matched and matched.get("id"):
            item_id = matched["id"]
    result = buy_item(item_id=item_id, quantity=qty)
    status = result.get("result", "error")
    reason = result.get("reason") or result.get("error", "")
    print(f"{Colors.BOLD}🤖 Agent (direct mode):{Colors.RESET} Purchase of {item_name} ended with {status} ({reason}).")


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AgentPass Demo Shopping Agent (Gemini function calling + --no-llm fallback)"
    )
    parser.add_argument(
        "--scenario",
        choices=["all", "approved", "denied", "pending"],
        default="all",
        help="Scenario to run (default: all)",
    )
    parser.add_argument(
        "--task",
        type=str,
        default=None,
        help="Custom shopping task prompt (requires Gemini LLM mode)",
    )
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Bypass Gemini and invoke store API purchases directly",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="gemini-2.5-flash",
        help="Gemini model name (default: gemini-2.5-flash)",
    )
    return parser


def main() -> None:
    global AGENTPASS_URL, AGENT_TOKEN

    load_dotenv()
    args = build_arg_parser().parse_args()

    AGENTPASS_URL = os.getenv("AGENTPASS_URL", "http://localhost:8000").rstrip("/")
    AGENT_TOKEN = os.getenv("AGENT_TOKEN", "").strip()
    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()

    if not AGENT_TOKEN or AGENT_TOKEN == "paste_token_from_dashboard":
        print(
            f"{Colors.RED}❌ Missing AGENT_TOKEN.{Colors.RESET} "
            "Create an agent in the AgentPass dashboard and set AGENT_TOKEN in agent/.env."
        )
        sys.exit(1)

    if not args.no_llm and (not gemini_api_key or gemini_api_key == "your_key_here"):
        print(
            f"{Colors.RED}❌ Missing GEMINI_API_KEY.{Colors.RESET} "
            "Set GEMINI_API_KEY in agent/.env or pass --no-llm to run without Gemini."
        )
        sys.exit(1)

    if args.no_llm and args.task:
        print(f"{Colors.RED}❌ --task requires Gemini LLM mode (cannot be combined with --no-llm).{Colors.RESET}")
        sys.exit(1)

    fetch_manifest()

    try:
        if args.no_llm:
            keys = ["approved", "denied", "pending"] if args.scenario == "all" else [args.scenario]
            for key in keys:
                run_no_llm_scenario(key)
        else:
            from google import genai

            client = genai.Client(api_key=gemini_api_key)
            if args.task:
                run_gemini_task(client, args.model, args.task)
            else:
                keys = ["approved", "denied", "pending"] if args.scenario == "all" else [args.scenario]
                for key in keys:
                    run_gemini_task(client, args.model, SCENARIO_TASKS[key])
    except AgentTokenRejectedError as exc:
        print(f"\n{Colors.RED}🛑 Agent token rejected: {exc}{Colors.RESET}")
        sys.exit(1)
    except Exception as exc:
        print(f"\n{Colors.RED}❌ Agent execution failed: {exc}{Colors.RESET}")
        print(f"{Colors.YELLOW}Tip:{Colors.RESET} Retry with `python demo_agent.py --no-llm` if Gemini quota/API failed.")
        sys.exit(1)

    print(f"\n{Colors.GREEN}✨ Demo run finished.{Colors.RESET}")


if __name__ == "__main__":
    main()
