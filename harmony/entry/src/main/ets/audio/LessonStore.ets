import { fileIo as fs } from '@kit.CoreFileKit';
import { http } from '@kit.NetworkKit';
import { webview } from '@kit.ArkWeb';
import { AppState } from '../common/AppState';
import { Site } from '../common/Site';
import { LessonRules } from './LessonRules';

/**
 * 随身听: today's lesson kept on the phone so it plays with no network (as Android's audio/LessonStore.kt). The page says
 * how long it may be kept (`pin: {until}`, seconds since 1970); past that it goes, and at most MAX lessons stay. Only this
 * site's own files, with the login cookie. The file lists the learner's words, so it goes with the account (forget()).
 */
export class LessonStore {
  private static readonly MAX_BYTES: number = 120 * 1024 * 1024;
  private static busy: Set<string> = new Set<string>();
  private static generation: number = 0;

  private static write(path: string, text: string): void {
    const f = fs.openSync(path, fs.OpenMode.READ_WRITE | fs.OpenMode.CREATE | fs.OpenMode.TRUNC);
    try {
      fs.writeSync(f.fd, text);
    } finally {
      fs.closeSync(f);
    }
  }

  private static dir(): string {
    const ctx = AppState.context;
    const d = (ctx ? ctx.filesDir : '') + '/lessons';
    try {
      if (!fs.accessSync(d)) {
        fs.mkdirSync(d);
      }
    } catch (e) {
      AppState.warn('lessons dir: ' + JSON.stringify(e));
    }
    return d;
  }

  private static audioPath(src: string): string {
    return LessonStore.dir() + '/' + LessonRules.nameOf(Site.abs(src)) + '.m4a';
  }

  private static until(path: string): number {
    try {
      return Number(fs.readTextSync(path.replace('.m4a', '.until')).trim());
    } catch (e) {
      return 0;
    }
  }

  /** The kept file for src, if there is one and it has not expired. */
  static file(src: string): string {
    try {
      const p = LessonStore.audioPath(src);
      if (fs.accessSync(p) && fs.statSync(p).size > 0 && !LessonRules.expired(LessonStore.until(p), Date.now())) {
        return p;
      }
    } catch (e) {
      // none
    }
    return '';
  }

  /** Expired lessons, and all but the newest MAX, go. */
  static purge(): void {
    try {
      const d = LessonStore.dir();
      const kept = new Map<string, number>();
      fs.listFileSync(d).forEach((f: string) => {
        if (f.endsWith('.m4a')) {
          kept.set(f.replace('.m4a', ''), LessonStore.until(d + '/' + f));
        } else if (f.endsWith('.part')) {
          fs.unlinkSync(d + '/' + f);
        }
      });
      LessonRules.drop(kept, Date.now()).forEach((n: string) => {
        try { fs.unlinkSync(d + '/' + n + '.m4a'); } catch (e) { /* gone */ }
        try { fs.unlinkSync(d + '/' + n + '.until'); } catch (e) { /* gone */ }
      });
    } catch (e) {
      AppState.warn('lessons purge: ' + JSON.stringify(e));
    }
  }

  /** Every kept lesson goes (signing out, 撤回同意, another account), and a download on its way stores nothing. */
  static clear(): void {
    LessonStore.generation++;
    try {
      const d = LessonStore.dir();
      fs.listFileSync(d).forEach((f: string) => {
        try { fs.unlinkSync(d + '/' + f); } catch (e) { /* gone */ }
      });
    } catch (e) {
      AppState.warn('lessons clear: ' + JSON.stringify(e));
    }
  }

  /** Fetch src into the store unless it is there; false if it could not be had (the player streams meanwhile). */
  static async pin(src: string, untilSec: number): Promise<boolean> {
    const url = Site.abs(src);
    if (!Site.isOwn(url) || LessonRules.expired(untilSec, Date.now())) {
      return false;
    }
    const key = LessonRules.nameOf(url);
    if (LessonStore.busy.has(key)) {
      return false;
    }
    LessonStore.busy.add(key);
    const mine = LessonStore.generation;
    try {
      LessonStore.purge();
      const f = LessonStore.audioPath(src);
      const meta = f.replace('.m4a', '.until');
      if (LessonStore.file(src) !== '') {
        LessonStore.write(meta, String(untilSec));
        return true;
      }
      const part = f + '.part';
      const headers: Record<string, string> = { 'User-Agent': Site.userAgent };
      try {
        const c = webview.WebCookieManager.fetchCookieSync(url);
        if (c) {
          headers['Cookie'] = c;
        }
      } catch (e) {
        // a guest
      }
      try { fs.unlinkSync(part); } catch (e) { /* none */ }
      // the whole file at once (a lesson is 2–5 MB), written to a part file and renamed when whole
      const req = http.createHttp();
      let ok = false;
      try {
        const r = await req.request(url, { method: http.RequestMethod.GET, header: headers, expectDataType: http.HttpDataType.ARRAY_BUFFER,
          connectTimeout: 10000, readTimeout: 60000, maxLimit: LessonStore.MAX_BYTES } as http.HttpRequestOptions);
        if (r.responseCode === 200 && r.result instanceof ArrayBuffer && r.result.byteLength > 0 && mine === LessonStore.generation) {
          const f2 = fs.openSync(part, fs.OpenMode.READ_WRITE | fs.OpenMode.CREATE | fs.OpenMode.TRUNC);
          try {
            fs.writeSync(f2.fd, r.result);
          } finally {
            fs.closeSync(f2);
          }
          ok = true;
        }
      } catch (e) {
        AppState.warn('pin fetch: ' + JSON.stringify(e));
      }
      req.destroy();
      // an empty body is not a lesson; nor is anything stored after the account changed
      if (!ok || mine !== LessonStore.generation || !fs.accessSync(part) || fs.statSync(part).size === 0) {
        try { fs.unlinkSync(part); } catch (e) { /* none */ }
        return false;
      }
      LessonStore.write(meta, String(untilSec));  // before the file shows: a lesson without its date is never played
      fs.renameSync(part, f);
      // Concurrent downloads can all have passed the pre-download limit.
      LessonStore.purge();
      return LessonStore.file(src) !== '';
    } catch (e) {
      AppState.warn('lesson pin: ' + JSON.stringify(e));
      return false;
    } finally {
      LessonStore.busy.delete(key);
    }
  }
}
