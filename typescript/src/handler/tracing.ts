import { logger } from "../logger.js";
import type { Request } from "../schemas.js";

type TraceContext = (
  fields: { testCaseId: string; turnId?: string },
  callback: () => unknown
) => unknown;

const CONFIDENT_TRACE: string = "confident-trace";

let traceContext: Promise<TraceContext | undefined> | undefined;

function loadTraceContext(): Promise<TraceContext | undefined> {
  traceContext ??= import(CONFIDENT_TRACE).then(
    (sdk) => sdk.traceContext as TraceContext | undefined,
    () => undefined
  );
  return traceContext;
}

/**
 * Puts the test case and turn IDs on the traces the handler starts, when it is
 * traced with confident-trace. Never fails the request, and always runs the
 * handler exactly once.
 */
export async function linkTraces<T>(
  request: Request,
  run: () => T | Promise<T>
): Promise<T> {
  const { testCaseId, turnId } = request;
  const withContext = testCaseId ? await loadTraceContext() : undefined;
  if (!testCaseId || !withContext) {
    return run();
  }

  let started = false;
  const runOnce = () => {
    started = true;
    return run();
  };
  try {
    return (await withContext(
      { testCaseId, ...(turnId ? { turnId } : {}) },
      runOnce
    )) as T;
  } catch (e) {
    if (started) {
      throw e;
    }
    logger.error(
      `could not link traces: ${e instanceof Error ? e.message : String(e)}`
    );
    return run();
  }
}
