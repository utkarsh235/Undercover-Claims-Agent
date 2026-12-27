import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { usePoll } from "./usePoll";

afterEach(() => {
  vi.useRealTimers();
});

it("loads at once and again on each interval", async () => {
  vi.useFakeTimers();
  const load = vi.fn().mockResolvedValueOnce(1).mockResolvedValueOnce(2);
  const { result } = renderHook(() => usePoll(load, 1000));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(result.current.data).toBe(1);
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(result.current.data).toBe(2);
  expect(load).toHaveBeenCalledTimes(2);
});

it("reports an error and clears it when a load succeeds", async () => {
  vi.useFakeTimers();
  const load = vi
    .fn()
    .mockRejectedValueOnce(new Error("offline"))
    .mockRejectedValueOnce("still offline")
    .mockResolvedValueOnce("back");
  const { result } = renderHook(() => usePoll(load, 1000));
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(result.current.error).toBe("offline");
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(result.current.error).toBe("still offline");
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(result.current.error).toBeUndefined();
  expect(result.current.data).toBe("back");
});

it("stops polling when unmounted", async () => {
  vi.useFakeTimers();
  const load = vi.fn().mockResolvedValue(1);
  const { unmount } = renderHook(() => usePoll(load, 1000));
  await act(() => vi.advanceTimersByTimeAsync(0));
  unmount();
  await vi.advanceTimersByTimeAsync(5000);
  expect(load).toHaveBeenCalledTimes(1);
});

it("loads once when there is no interval", async () => {
  vi.useFakeTimers();
  const load = vi.fn().mockResolvedValue("once");
  const { result } = renderHook(() => usePoll(load, null));
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(result.current.data).toBe("once");
  expect(load).toHaveBeenCalledTimes(1);
});

// A promise the test settles when it chooses, to stand in for a slow backend.
function deferred<T>() {
  const settle: ((value: T) => void)[] = [];
  const promise = new Promise<T>((resolve) => {
    settle.push(resolve);
  });
  return {
    promise,
    resolve: (value: T) => {
      for (const done of settle) done(value);
    },
  };
}

it("skips a poll while the last one is still loading", async () => {
  vi.useFakeTimers();
  const pending = deferred<number>();
  const load = vi.fn(() => pending.promise);
  renderHook(() => usePoll(load, 1000));
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(load).toHaveBeenCalledTimes(1);
  await act(async () => {
    pending.resolve(1);
    await pending.promise;
  });
  await act(() => vi.advanceTimersByTimeAsync(1000));
  expect(load).toHaveBeenCalledTimes(2);
});

it("drops a slow reply once it loads something else", async () => {
  const slow = deferred<string>();
  const loadSlow = () => slow.promise;
  const loadFast = () => Promise.resolve("new claim");
  const { result, rerender } = renderHook(({ load }) => usePoll(load, null), {
    initialProps: { load: loadSlow },
  });
  rerender({ load: loadFast });
  await act(async () => {
    await Promise.resolve();
  });
  expect(result.current.data).toBe("new claim");
  await act(async () => {
    slow.resolve("old claim");
    await slow.promise;
  });
  expect(result.current.data).toBe("new claim");
});
