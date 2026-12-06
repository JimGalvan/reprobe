import logging
from uuid import uuid4

from langchain_core.tools import BaseTool, tool
from navgent.browser.session import BrowserSession
from navgent.shared.events import publish_custom_event

from app.reproduction.findings import finding_payloads
from app.reproduction.verdict import Verdict, VerdictReport, check_observed

logger = logging.getLogger(__name__)


def build_reproduction_tools(browser: BrowserSession) -> list[BaseTool]:
    @tool(args_schema=VerdictReport)
    async def report_verdict(
            verdict: Verdict, expected: str, observed: str, reason: str, step_number: int | None = None,
    ) -> str:
        """Report whether the bug reproduced. Call once, after checking the assertion, while the value is on screen.

        `observed` quotes page text, or a form field as `Label: value` with `(empty)` for a blank field.
        Separate several quotes with `; `, such as `First Name: r; Last Name: (empty)`.
        For `reproduced`, each quote that appears once on screen is outlined in the recording.
        """
        if verdict != "inconclusive":
            async with browser.lock:
                page_text = await browser.get_page_text()
                form_values = await browser.get_form_values()
            problem = check_observed(observed, page_text + "\n" + "\n".join(form_values))
            if problem:
                return problem
        verdict_id = uuid4().hex
        publish_custom_event("reproduction.verdict", {
            "verdict": verdict,
            "expected": expected,
            "observed": observed,
            "step_number": step_number,
            "reason": reason,
            "verdict_id": verdict_id,
        })
        if verdict == "reproduced":
            await publish_findings(verdict_id, observed, expected, step_number)
        return "Verdict recorded. Finish with a one-line summary."

    async def publish_findings(verdict_id: str, observed: str, expected: str, step_number: int | None) -> None:
        try:
            async with browser.lock:
                payloads = await finding_payloads(browser, verdict_id, observed, expected, step_number)
        except Exception:
            logger.warning("Could not locate the finding on screen", exc_info=True)
            return
        for payload in payloads:
            publish_custom_event("reproduction.finding", payload)

    return [report_verdict]
