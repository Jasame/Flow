import { describe, it, expect } from '@ohos/hypium';
import { LessonRules } from '../main/ets/audio/LessonRules';

/** What stays on the phone of the day's lessons (audio/LessonRules.ets), as Android's LessonStoreTest. */
export default function lessonsTest() {
  describe('LessonRules', () => {
    it('expiredByTheSecondsTheServerGave', 0, () => {
      expect(LessonRules.expired(1000, 1000001)).assertTrue();
      expect(LessonRules.expired(1000, 1000000)).assertTrue();
      expect(LessonRules.expired(1000, 999000)).assertFalse();
    });

    it('dropsExpiredThenOldestBeyondThree', 0, () => {
      const kept = new Map<string, number>();
      kept.set('a', 500000);
      kept.set('b', 600000);
      kept.set('c', 700000);
      kept.set('d', 800000);
      kept.set('old', 10);
      const g2 = LessonRules.drop(kept, 100000);
      expect(g2.indexOf('old') >= 0).assertTrue();
      expect(g2.indexOf('a') >= 0).assertTrue();
      expect(g2.length).assertEqual(2);
    });

    it('anotherAddressIsAnotherFile', 0, () => {
      expect(LessonRules.nameOf('https://x/a.m4a') === LessonRules.nameOf('https://x/a.m4a')).assertTrue();
      expect(LessonRules.nameOf('https://x/a.m4a') === LessonRules.nameOf('https://x/b.m4a')).assertFalse();
    });
  });
}
