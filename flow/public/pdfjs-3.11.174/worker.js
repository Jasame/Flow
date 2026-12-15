/* Flow's own start for pdf.js's worker in Safari 15.0–15.3 (71-import-pdf.js pdfLib), which has no .at(): pdf.js needs it
   and its legacy build does not bring it. Other browsers start pdf.worker.min.js itself. */
[Array, String, Object.getPrototypeOf(Int8Array)].forEach(function (T) {
  if (T.prototype.at) return;
  Object.defineProperty(T.prototype, 'at', { configurable: true, writable: true, value: function (n) {
    n = Math.trunc(n) || 0;
    return this[n < 0 ? this.length + n : n];
  } });
});
importScripts('pdf.worker.min.js' + self.location.search);  // ?again=1 after a download that hung
