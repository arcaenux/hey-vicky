"""Tools for lessons: she learns how you want things, but only with your yes."""

import sqlite3

from vicky.memory.lessons import LONGEST_LESSON, MOST_LESSONS, add_lesson, all_lessons, delete_lesson
from vicky.tools.planning import as_number
from vicky.tools.toolbox import Tool, ToolProblem


def learning_tools(db: sqlite3.Connection) -> list[Tool]:
    """The tools to learn and to unlearn."""

    def check(lesson: str) -> str:
        lesson = " ".join(lesson.split())
        if len(lesson) > LONGEST_LESSON:
            raise ToolProblem(f"a lesson is one short rule, at most {LONGEST_LESSON} letters")
        if len(all_lessons(db)) >= MOST_LESSONS:
            raise ToolProblem("there are too many lessons. One has to go first")
        return lesson

    def learn(lesson: str) -> str:
        return f"Learned as number {add_lesson(db, check(lesson))}."

    def find(number: int) -> sqlite3.Row:
        for row in all_lessons(db):
            if row["id"] == as_number(number):
                return row
        raise ToolProblem("there is no lesson with this number")

    def unlearn(number: int) -> str:
        delete_lesson(db, find(number)["id"])
        return "Unlearned."

    return [
        Tool(
            "learn",
            "Remember how the user wants you to do things from now on. Use it when they correct "
            "how you work or talk. Write one short rule.",
            learn,
            {"lesson": {"type": "string"}},
            ("lesson",),
            question=lambda lesson: f"Shall I remember this for the future: “{check(lesson)}”",
        ),
        Tool(
            "unlearn",
            "Take back a lesson.",
            unlearn,
            {"number": {"type": "integer"}},
            ("number",),
            question=lambda number: f"Shall I forget this lesson: “{find(number)['text']}”",
        ),
    ]
