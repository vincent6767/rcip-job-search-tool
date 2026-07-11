import json

from rcip.llm_client import get_client, get_model

SKILLS_FIT_SYSTEM_PROMPT = (
    "You score how well a candidate's resume matches a job posting's requirements. "
    'Respond with strict JSON only: {"score": <0-100 integer>, "rationale": "<1-2 sentences>"}. '
    "The rationale should name specific matched or missing skills."
)


class SkillsFitError(RuntimeError):
    pass


def score_skills_fit(
    resume_text: str, job_title: str, job_description_text: str | None
) -> tuple[float, str]:
    """Calls the Anthropic API to compare the resume against the job description.

    Raises SkillsFitError on any failure -- Stage 4 orchestration catches this, skips
    the job (logs 'failed', leaves it unscored for the next run), and never guesses a
    score or halts the whole run for one flaky call (per spec.md Stage 4 decision).
    """
    client = get_client()
    jd_text = job_description_text or "(no job description text available)"
    user_prompt = (
        f"Job title: {job_title}\n\nJob description:\n{jd_text}\n\n"
        f"Resume:\n{resume_text}\n\n"
        "How well does this resume match this job? Respond with the JSON object only."
    )
    try:
        response = client.messages.create(
            model=get_model(),
            max_tokens=300,
            system=SKILLS_FIT_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
        )
    except Exception as exc:
        raise SkillsFitError(f"skills_fit API call failed: {exc}") from exc

    if response.stop_reason == "refusal":
        raise SkillsFitError("skills_fit API call was refused")

    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise SkillsFitError("skills_fit API response had no text content")

    text = text.strip()
    if text.startswith("```"):
        text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()

    try:
        parsed = json.loads(text)
        score = float(parsed["score"])
        rationale = str(parsed["rationale"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        raise SkillsFitError(f"skills_fit API response was not valid JSON: {text!r}") from exc

    score = max(0.0, min(100.0, score))
    return score, rationale
