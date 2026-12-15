import plannerTest from './Planner.test';
import consentTest from './Consent.test';
import lessonsTest from './Lessons.test';
import filePickTest from './FilePick.test';

export default function testsuite() {
  plannerTest();
  consentTest();
  lessonsTest();
  filePickTest();
}
