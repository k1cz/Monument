package app.homephotos

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.viewModels

class MainActivity : ComponentActivity() {
    private val model: Model by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(SystemBarStyle.dark(0), SystemBarStyle.dark(0))
        if (savedInstanceState == null) open(intent)
        setContent { AppTheme { Root(model) } }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        open(intent)
    }

    override fun onStart() {
        super.onStart()
        (application as HomeApp).watch.start()
    }

    override fun onStop() {
        model.naming.now()
        model.belonging.now()
        (application as HomeApp).watch.stop()
        super.onStop()
    }

    private fun open(intent: Intent) {
        when (intent.getStringExtra("tab")) {
            "backup" -> model.tab.value = Tab.BACKUP
            "memories" -> if (model.home.link.value != null) {
                model.pages.clear()
                model.pages += Page.Memories
            }
        }
    }
}
