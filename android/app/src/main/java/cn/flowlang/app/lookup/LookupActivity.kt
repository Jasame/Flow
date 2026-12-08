package cn.flowlang.app.lookup

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Toast
import cn.flowlang.app.MainActivity
import cn.flowlang.app.R

/**
 * 「语流查词」 from other apps: the selection menu (ACTION_PROCESS_TEXT) and the share sheet (ACTION_SEND, text/plain).
 * No screen of its own: it opens 语流 at #/lookup/<the text> (LookupText) and is gone. The text is not kept or sent
 * anywhere else; the first start's question still comes first (MainActivity). Declared in the 内测版 only for now
 * (src/beta/AndroidManifest.xml).
 */
class LookupActivity : Activity() {
    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        val raw = when (intent?.action) {
            Intent.ACTION_PROCESS_TEXT -> intent.getCharSequenceExtra(Intent.EXTRA_PROCESS_TEXT)
            Intent.ACTION_SEND -> intent.getCharSequenceExtra(Intent.EXTRA_TEXT)
            else -> null
        }
        val path = LookupText.path(raw)
        if (path == null) Toast.makeText(this, R.string.lookup_nothing, Toast.LENGTH_SHORT).show()
        else startActivity(Intent(this, MainActivity::class.java).putExtra(MainActivity.EXTRA_PATH, path)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP))
        finish()  // Theme.NoDisplay: it must be gone before it would be shown
    }
}
