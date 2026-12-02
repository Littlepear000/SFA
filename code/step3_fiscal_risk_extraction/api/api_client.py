import json
import time
from typing import Any
from pathlib import Path

import requests

from api.azure_auth import make_api_session
from config.config import (
    API_TIMEOUT_SECONDS,
    INITIAL_RETRY_DELAY_SECONDS,
    MAX_API_ATTEMPTS,
    MAX_RETRY_DELAY_SECONDS,
)


RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class IMFAPIClient:
    """
    Small wrapper around the IMF Responses API.

    Responsibilities:
    - manage the API endpoint and Azure token manager
    - send POST requests
    - refresh the token after a 401
    - retry temporary HTTP and network errors
    """

    def __init__(self):
        (
            self.responses_url,
            self.token_manager,
            self.model,
        ) = make_api_session()

    def post(
        self,
        payload: dict[str, Any],
        timeout: int = API_TIMEOUT_SECONDS,
    ) -> requests.Response:
        """
        Send a POST request to the IMF Responses API.

        Automatically:
        - refreshes the Azure token after HTTP 401
        - retries temporary HTTP errors
        - retries connection/time-out errors
        """

        payload_json = json.dumps(payload)

        retry_delay = INITIAL_RETRY_DELAY_SECONDS
        force_token_refresh = False

        for attempt in range(1, MAX_API_ATTEMPTS + 1):

            try:
                response = requests.post(
                    self.responses_url,
                    headers=self.token_manager.get_headers(
                        force_refresh=force_token_refresh
                    ),
                    data=payload_json,
                    timeout=timeout,
                )

            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
            ) as exc:

                if attempt == MAX_API_ATTEMPTS:
                    raise RuntimeError(
                        f"API request failed after {attempt} attempts: {exc}"
                    ) from exc

                print(
                    f"  Network error on attempt {attempt}/{MAX_API_ATTEMPTS}. "
                    f"Retrying in {retry_delay:.1f}s...",
                    flush=True,
                )

                time.sleep(retry_delay)
                retry_delay = min(
                    retry_delay * 2,
                    MAX_RETRY_DELAY_SECONDS,
                )
                continue

            # Token was accepted and request succeeded.
            if response.status_code == 200:
                return response

            # Azure token rejected.
            if response.status_code == 401:

                if attempt == MAX_API_ATTEMPTS:
                    return response

                print(
                    "  Azure AD token rejected (401). "
                    "Refreshing token and retrying...",
                    flush=True,
                )

                force_token_refresh = True
                continue

            # Temporary server/rate-limit error.
            if response.status_code in RETRYABLE_STATUS_CODES:

                if attempt == MAX_API_ATTEMPTS:
                    return response

                retry_after = response.headers.get("Retry-After")

                if retry_after:
                    try:
                        wait_seconds = float(retry_after)
                    except ValueError:
                        wait_seconds = retry_delay
                else:
                    wait_seconds = retry_delay

                print(
                    f"  API returned HTTP {response.status_code}. "
                    f"Retrying in {wait_seconds:.1f}s...",
                    flush=True,
                )

                time.sleep(wait_seconds)

                retry_delay = min(
                    retry_delay * 2,
                    MAX_RETRY_DELAY_SECONDS,
                )

                force_token_refresh = False
                continue

            # Non-retryable error.
            return response

        raise RuntimeError("API request failed unexpectedly.")

    def post_json(
        self,
        payload: dict[str, Any],
        timeout: int = API_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """
        Send a request and return the response parsed as JSON.

        Raises an error if the API returns a non-200 response
        or invalid JSON.
        """

        response = self.post(
            payload=payload,
            timeout=timeout,
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"IMF API returned HTTP {response.status_code}: "
                f"{response.text[:1000]}"
            )

        try:
            return response.json()

        except ValueError as exc:
            raise RuntimeError(
                "IMF API returned a response that could not be parsed as JSON."
            ) from exc
            
    def extract(
        self,
        prompt: str,
        timeout: int = API_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """
        Send a fiscal-risk extraction prompt to the IMF Responses API
        and return the model's JSON result.
        """

        payload = {
            "model": self.model,
            "input": prompt,
        }

        response = self.post(
            payload=payload,
            timeout=timeout,
        )

        if response.status_code != 200:
            raise RuntimeError(
                f"IMF API returned HTTP {response.status_code}: "
                f"{response.text[:1000]}"
            )

        try:
            api_result = response.json()

        except ValueError as exc:
            raise RuntimeError(
                "IMF API returned invalid JSON."
            ) from exc

        # Find the model's output message.
        for output_item in api_result.get("output", []):

            if output_item.get("type") != "message":
                continue

            for content_item in output_item.get("content", []):

                if content_item.get("type") != "output_text":
                    continue

                text = content_item.get("text")

                if not text:
                    continue

                # ---------------------------------------------------------
                # First attempt: parse the model's response directly.
                # ---------------------------------------------------------
                try:
                    return json.loads(text)

                except json.JSONDecodeError as exc:

                    # Save the original invalid output for diagnosis.
                    debug_dir = Path("data") / "debug"
                    debug_dir.mkdir(parents=True, exist_ok=True)

                    debug_file = (
                        debug_dir / "last_invalid_model_output.txt"
                    )

                    debug_file.write_text(
                        text,
                        encoding="utf-8",
                    )

                    print(
                        f"\nJSON parsing failed at line {exc.lineno}, "
                        f"column {exc.colno}. "
                        f"Raw output saved to: {debug_file}",
                        flush=True,
                    )

                    # -----------------------------------------------------
                    # Second attempt: ask the model to reproduce the same
                    # extraction as syntactically valid JSON.
                    # -----------------------------------------------------
                    correction_prompt = f"""
Your previous response was not valid JSON.

Return the SAME extraction again as valid JSON.

IMPORTANT:
- Preserve the substantive extraction.
- Preserve all events, values, evidence, categories, and explanations.
- Do not add or remove substantive content.
- Do not add explanations outside the JSON.
- Do not use markdown or code fences.
- Return JSON only.
- Make sure every string is properly quoted and escaped.
- Make sure all commas, brackets, and braces are correct.
- The response must be directly parseable by Python json.loads().

Here is your previous response:

{text}
"""

                    correction_payload = {
                        "model": self.model,
                        "input": correction_prompt,
                    }

                    print(
                        "  Retrying once with an explicit "
                        "JSON-format correction request...",
                        flush=True,
                    )

                    correction_response = self.post(
                        payload=correction_payload,
                        timeout=timeout,
                    )

                    if correction_response.status_code != 200:
                        raise RuntimeError(
                            f"JSON correction request returned HTTP "
                            f"{correction_response.status_code}: "
                            f"{correction_response.text[:1000]}"
                        )

                    try:
                        correction_result = correction_response.json()

                    except ValueError as correction_api_exc:
                        raise RuntimeError(
                            "JSON correction request returned "
                            "invalid API JSON."
                        ) from correction_api_exc

                    # Find output_text in the correction response.
                    correction_text = None

                    for correction_output_item in correction_result.get(
                        "output", []
                    ):

                        if correction_output_item.get("type") != "message":
                            continue

                        for correction_content_item in correction_output_item.get(
                            "content", []
                        ):

                            if correction_content_item.get("type") != "output_text":
                                continue

                            correction_text = correction_content_item.get("text")

                            if correction_text:
                                break

                        if correction_text:
                            break

                    if not correction_text:
                        raise RuntimeError(
                            "JSON correction request did not contain "
                            "usable output_text."
                        )

                    # Try to parse the corrected response.
                    try:
                        return json.loads(correction_text)

                    except json.JSONDecodeError as correction_exc:

                        retry_debug_file = (
                            debug_dir
                            / "last_invalid_model_output_retry.txt"
                        )

                        retry_debug_file.write_text(
                            correction_text,
                            encoding="utf-8",
                        )

                        raise RuntimeError(
                            "Model returned invalid JSON twice. "
                            f"Original error: line {exc.lineno}, "
                            f"column {exc.colno}. "
                            f"Correction error: line "
                            f"{correction_exc.lineno}, "
                            f"column {correction_exc.colno}. "
                            f"Original output saved to: {debug_file}. "
                            f"Correction output saved to: "
                            f"{retry_debug_file}."
                        ) from correction_exc

        raise RuntimeError(
            "IMF API response did not contain a usable output_text message."
        )