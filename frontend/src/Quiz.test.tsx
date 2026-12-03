// @vitest-environment jsdom
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";
import Quiz, { QUIZ_TRACKS } from "./Quiz";
import { quizzes } from "./knowledge-data";

afterEach(cleanup);

const FIRST = QUIZ_TRACKS[0];
const SECOND = QUIZ_TRACKS[1];

const choose = async (user: ReturnType<typeof userEvent.setup>, prompt: string, optionIndex: number, options: string[]) => {
  const article = screen.getByRole("heading", { name: prompt }).closest("article");
  if (!article) throw new Error("Question container is missing");
  await user.click(within(article).getByRole("button", {
    name: `${String.fromCharCode(65 + optionIndex)} ${options[optionIndex]}`,
  }));
};

test("provides at least four tracks with at least seven questions, each well-formed", () => {
  expect(QUIZ_TRACKS.length).toBeGreaterThanOrEqual(4);
  for (const track of QUIZ_TRACKS) {
    expect(quizzes[track].length, track).toBeGreaterThanOrEqual(7);
    for (const question of quizzes[track]) {
      expect(question.options.length).toBeGreaterThanOrEqual(3);
      expect(question.correct).toBeGreaterThanOrEqual(0);
      expect(question.correct).toBeLessThan(question.options.length);
      expect(question.explanation.length).toBeGreaterThan(20);
    }
  }
});

test("requires every answer, grades the selected track, and resets when the track changes", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const grade = screen.getByRole("button", { name: `Check all ${quizzes[FIRST].length} answers` });
  expect(grade.hasAttribute("disabled")).toBe(true);
  for (const question of quizzes[FIRST]) {
    await choose(user, question.prompt, question.correct, question.options);
  }
  await user.click(grade);
  expect(screen.getByRole("status").textContent).toContain(`${quizzes[FIRST].length} / ${quizzes[FIRST].length} correct`);
  await user.click(screen.getByRole("button", { name: SECOND }));
  expect(screen.queryByRole("status")).toBeNull();
  expect(screen.getByRole("button", { name: `Check all ${quizzes[SECOND].length} answers` }).hasAttribute("disabled")).toBe(true);
});

test("grants no credit for an incorrect answer", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  for (const question of quizzes[FIRST]) {
    const wrong = (question.correct + 1) % question.options.length;
    await choose(user, question.prompt, wrong, question.options);
  }
  await user.click(screen.getByRole("button", { name: `Check all ${quizzes[FIRST].length} answers` }));
  expect(screen.getByRole("status").textContent).toContain(`0 / ${quizzes[FIRST].length} correct`);
});

test("reveals an explanation only after grading", async () => {
  const user = userEvent.setup();
  render(<Quiz />);
  const question = quizzes[FIRST][0];
  expect(screen.queryByText(question.explanation)).toBeNull();
  for (const item of quizzes[FIRST]) await choose(user, item.prompt, item.correct, item.options);
  await user.click(screen.getByRole("button", { name: `Check all ${quizzes[FIRST].length} answers` }));
  expect(screen.getByText(question.explanation)).toBeTruthy();
});
