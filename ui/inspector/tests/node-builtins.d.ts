declare module 'node:test' {
  export type TestFn = () => void | Promise<void>;
  export function describe(name: string, fn: () => void): void;
  export function it(name: string, fn: TestFn): void;
  export function test(name: string, fn: TestFn): void;
}

declare module 'node:assert/strict' {
  function assert(value: unknown, message?: string): asserts value;
  namespace assert {
    function equal<T>(actual: unknown, expected: T, message?: string): asserts actual is T;
    function deepEqual<T>(actual: unknown, expected: T, message?: string): asserts actual is T;
    function ok(value: unknown, message?: string): asserts value;
    function match(value: string, regExp: RegExp, message?: string): void;
    function doesNotMatch(value: string, regExp: RegExp, message?: string): void;
    function notEqual(actual: unknown, expected: unknown, message?: string): void;
    function throws(fn: () => unknown, error?: unknown, message?: string): void;
    function rejects(fn: Promise<unknown> | (() => Promise<unknown>), error?: unknown, message?: string): Promise<void>;
  }
  export default assert;
}
