import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { REFRESH_MS, useData } from "./useData";

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

it("loads again a second after each answer, never while a load is waiting", async () => {
  const answers: ((value: string) => void)[] = [];
  const load = vi.fn(
    () =>
      new Promise<string>((resolve) => {
        answers.push(resolve);
      }),
  );
  const { result } = renderHook(() => useData(load, true));
  expect(load).toHaveBeenCalledTimes(1);

  await act(() => vi.advanceTimersByTimeAsync(REFRESH_MS * 5));
  expect(load).toHaveBeenCalledTimes(1);

  await act(async () => {
    answers[0]("first");
    await vi.advanceTimersByTimeAsync(0);
  });
  expect(result.current.data).toBe("first");
  expect(load).toHaveBeenCalledTimes(1);
  await act(() => vi.advanceTimersByTimeAsync(REFRESH_MS));
  expect(load).toHaveBeenCalledTimes(2);
});

it("loads once when it isn't asked to refresh, and stops when unmounted", async () => {
  const load = vi.fn(() => Promise.resolve("once"));
  const { result, unmount } = renderHook(() => useData(load, false));
  await act(() => vi.advanceTimersByTimeAsync(REFRESH_MS * 3));
  expect(result.current.data).toBe("once");
  expect(load).toHaveBeenCalledTimes(1);

  const refreshed = vi.fn(() => Promise.resolve("again"));
  const second = renderHook(() => useData(refreshed, true));
  await act(() => vi.advanceTimersByTimeAsync(0));
  second.unmount();
  await act(() => vi.advanceTimersByTimeAsync(REFRESH_MS * 3));
  expect(refreshed).toHaveBeenCalledTimes(1);
  unmount();
});
