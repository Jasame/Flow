import { picker } from '@kit.CoreFileKit';
import { photoAccessHelper } from '@kit.MediaLibraryKit';
import { AppState } from './AppState';
import { FilePick } from './FilePick';

/** Opens the system's own picker for a page's <input type=file> (rules in FilePick.ets); [] when nothing was picked. */
export class FilePicker {
  static async choose(accept: string[], multiple: boolean): Promise<string[]> {
    const ctx = AppState.context;
    if (!ctx) {
      return [];
    }
    try {
      if (FilePick.kind(accept) === 'photo') {
        const o = new photoAccessHelper.PhotoSelectOptions();
        o.MIMEType = photoAccessHelper.PhotoViewMIMETypes.IMAGE_TYPE;
        o.maxSelectNumber = FilePick.count(multiple);
        const r = await new photoAccessHelper.PhotoViewPicker().select(o);
        return r.photoUris ? r.photoUris : [];
      }
      const d = new picker.DocumentSelectOptions();
      d.maxSelectNumber = FilePick.count(multiple);
      const f = FilePick.filters(accept);
      if (f.length > 0) {
        d.fileSuffixFilters = f;
      }
      const uris = await new picker.DocumentViewPicker(ctx).select(d);
      return uris ? uris : [];
    } catch (e) {
      AppState.warn('file picker: ' + JSON.stringify(e));
      return [];
    }
  }
}
