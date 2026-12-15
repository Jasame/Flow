/**
 * What a page's <input type="file"> asks for (ArkWeb's FileSelectorParam.getAcceptType()), turned into what the system's own
 * picker should offer. No system calls here, so the local tests can check it. The learner picks the file in the system's
 * picker (DocumentViewPicker, PhotoViewPicker): the app asks for no storage permission and sees only what is picked.
 */
export class FilePick {
  /** 'photo' when every accepted type is an image (the photo picker); else 'document' (also when nothing is said). */
  static kind(accept: string[]): string {
    const types = FilePick.clean(accept);
    return types.length > 0 && types.every((t: string) => t.startsWith('image/') || FilePick.imageSuffix(t)) ? 'photo' : 'document';
  }

  /** Dotted file suffixes in the accept list (".srt", ".vtt"), lower case, each once; MIME types add theirs when known. */
  static suffixes(accept: string[]): string[] {
    const out: string[] = [];
    FilePick.clean(accept).forEach((t: string) => {
      let s = '';
      if (t.startsWith('.')) {
        s = t;
      } else if (t === 'application/pdf') {
        s = '.pdf';
      } else if (t === 'text/plain') {
        s = '.txt';
      } else if (t === 'text/vtt') {
        s = '.vtt';
      } else if (t === 'application/x-subrip') {
        s = '.srt';
      }
      if (s !== '' && out.indexOf(s) < 0) {
        out.push(s);
      }
    });
    return out;
  }

  /** The filter DocumentViewPicker takes: ['description|.srt,.vtt'] (empty: no filter, everything). */
  static filters(accept: string[]): string[] {
    const s = FilePick.suffixes(accept);
    return s.length > 0 ? ['可选的文件|' + s.join(',')] : [];
  }

  /** At most this many files; a page that did not ask for several gets one. */
  static count(multiple: boolean): number {
    return multiple ? 9 : 1;
  }

  private static clean(accept: string[]): string[] {
    const out: string[] = [];
    accept.forEach((a: string) => {
      a.split(',').forEach((p: string) => {
        const t = p.trim().toLowerCase();
        if (t !== '' && out.indexOf(t) < 0) {
          out.push(t);
        }
      });
    });
    return out;
  }

  private static imageSuffix(t: string): boolean {
    return ['.jpg', '.jpeg', '.png', '.gif', '.webp', '.heic', '.bmp'].indexOf(t) >= 0;
  }
}
