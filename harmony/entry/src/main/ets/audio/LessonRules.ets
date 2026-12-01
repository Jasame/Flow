/** 随身听 kept lessons: the rules, without any system calls so the local tests can check them (as Android's LessonStore). */
export class LessonRules {
  static readonly MAX: number = 3;

  /** A file name for src: its hash, so a lesson that changes (another address) is another file. */
  static nameOf(src: string): string {
    let h1 = 0x811c9dc5;
    let h2 = 0x01000193;
    for (let i = 0; i < src.length; i++) {
      const c = src.charCodeAt(i);
      h1 = Math.imul(h1 ^ c, 0x01000193) >>> 0;
      h2 = (Math.imul(h2, 31) + c) >>> 0;
    }
    return h1.toString(16) + h2.toString(16) + src.length.toString(16);
  }

  static expired(untilSec: number, nowMs: number): boolean {
    return untilSec * 1000 <= nowMs;
  }

  /** Which of kept (name → until) go: the expired ones, then the oldest `until` beyond MAX. */
  static drop(kept: Map<string, number>, nowMs: number): string[] {
    const gone: string[] = [];
    const live: string[][] = [];
    kept.forEach((until: number, name: string) => {
      if (LessonRules.expired(until, nowMs)) {
        gone.push(name);
      } else {
        live.push([name, String(until)]);
      }
    });
    live.sort((a: string[], b: string[]) => Number(b[1]) - Number(a[1]));
    live.slice(LessonRules.MAX).forEach((x: string[]) => gone.push(x[0]));
    return gone;
  }
}
