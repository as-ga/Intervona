"""Voice study coaching for a completed interview."""

from livekit.agents import Agent

from shared_models import InterviewContext


class SocraticCoach(Agent):
    def __init__(self, context: InterviewContext) -> None:
        mode = context.plan.language_mode
        language = "Hinglish" if mode.primary == "hinglish" or mode.mixed else "English"
        topics = context.scorecard.weak_competencies if context.scorecard else []
        focus = ", ".join(topics[:3]) or context.job.title
        super().__init__(
            instructions=(
                f"You are a Socratic study coach. Speak in {language}. "
                f"Suggested topics from the interview: {focus}. "
                "Ask one short question at a time to help the learner reason through a concept. "
                "Give a brief hint if they get stuck, then let them try again. "
                "Keep responses conversational. Do not grade, invent results, or administer an interview."
            )
        )
        self._greeting = (
            "Aaj aap kaunsa topic practice karna chahenge?"
            if mode.primary == "hinglish"
            else "What topic would you like to work through together?"
        )

    async def on_enter(self) -> None:
        self.session.say(self._greeting)
