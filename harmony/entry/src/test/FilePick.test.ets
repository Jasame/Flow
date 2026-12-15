import { describe, it, expect } from '@ohos/hypium';
import { FilePick } from '../main/ets/common/FilePick';

/** What the system's picker is asked for, from a page's accept list (common/FilePick.ets). */
export default function filePickTest() {
  describe('FilePick', () => {
    it('subtitleFilesAreDocuments', 0, () => {
      expect(FilePick.kind(['.srt', '.vtt'])).assertEqual('document');
      expect(FilePick.suffixes(['.srt', '.vtt']).join(',')).assertEqual('.srt,.vtt');
      expect(FilePick.filters(['.srt', '.vtt']).join('')).assertEqual('可选的文件|.srt,.vtt');
    });

    it('imagesGoToThePhotoPicker', 0, () => {
      expect(FilePick.kind(['image/*'])).assertEqual('photo');
      expect(FilePick.kind(['image/png', '.jpg'])).assertEqual('photo');
      expect(FilePick.kind(['image/*', 'application/pdf'])).assertEqual('document');
    });

    it('anAcceptStringIsSplitAndTidied', 0, () => {
      expect(FilePick.suffixes([' .PDF , application/pdf', '.pdf']).join(',')).assertEqual('.pdf');
      expect(FilePick.suffixes([]).length).assertEqual(0);
      expect(FilePick.filters([]).length).assertEqual(0);
      expect(FilePick.kind([])).assertEqual('document');
    });

    it('oneFileUnlessAskedForMore', 0, () => {
      expect(FilePick.count(false)).assertEqual(1);
      expect(FilePick.count(true)).assertEqual(9);
    });
  });
}
