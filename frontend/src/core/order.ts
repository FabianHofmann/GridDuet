/**
 * Runs one piece of work after the other, in the order in which they were asked for. One that
 * fails does not keep the next ones from running.
 */
export function inOrder() {
  let last: Promise<unknown> = Promise.resolve();
  return <T>(work: () => Promise<T>): Promise<T> => {
    const done = last.then(work);
    last = done.catch(() => {});
    return done;
  };
}
