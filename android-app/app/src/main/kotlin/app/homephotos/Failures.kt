package app.homephotos

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Checkbox
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

/**
 * Files that failed for one reason. It is said only once, and one tap deals with all of them, or with those that are ticked. [retry] and [drop]
 * are null when there is no point in them; [dropping] is what [drop] is called,
 * [side] is the margin where the list has none.
 */
fun <T> LazyListScope.failures(name: String, rows: List<T>, id: (T) -> String, picked: List<String>, onPick: (List<String>) -> Unit, why: @Composable () -> Unit, enabled: Boolean,
                               retry: ((List<T>) -> Unit)?, dropping: Int, drop: ((List<T>) -> Unit)?, side: Dp = 0.dp, row: @Composable (T) -> Unit) {
    val ticked = rows.filter { id(it) in picked }
    val these = ticked.ifEmpty { rows }
    @Composable
    fun label(text: Int) = stringResource(text) + when {
        rows.size == 1 -> ""
        ticked.isEmpty() -> " " + stringResource(R.string.fail_all, rows.size)
        else -> " (${ticked.size})"
    }
    fun run(what: (List<T>) -> Unit) {
        onPick(picked - these.map(id).toSet())
        what(these)
    }
    item("why $name") {
        Column(Modifier.padding(horizontal = side).fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(MaterialTheme.colorScheme.surfaceContainer).padding(14.dp, 12.dp, 14.dp, 6.dp), Arrangement.spacedBy(6.dp)) {
            why()
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (retry != null) FilledTonalButton({ run(retry) }, enabled = enabled) { Text(label(R.string.try_again)) }
                if (drop != null) TextButton({ run(drop) }, enabled = enabled) { Text(label(dropping)) }
            }
        }
    }
    items(rows, key = { "$name ${id(it)}" }) { one ->
        val on = id(one) in picked
        if (rows.size == 1 || retry == null && drop == null) Box(Modifier.padding(horizontal = side)) { row(one) }
        else Row(Modifier.padding(horizontal = side).fillMaxWidth().clip(RoundedCornerShape(12.dp)).toggleable(on, role = Role.Checkbox) { onPick(if (on) picked - id(one) else picked + id(one)) },
            verticalAlignment = Alignment.CenterVertically) {
            Box(Modifier.weight(1f)) { row(one) }
            Checkbox(on, null, Modifier.padding(end = 14.dp))
        }
    }
}

/** A file in a list that can be long. */
@Composable
fun LowRow(name: String, text: String, modifier: Modifier = Modifier, picture: @Composable () -> Unit, end: @Composable () -> Unit = {}) =
    Row(modifier.fillMaxWidth().padding(10.dp, 6.dp), Arrangement.spacedBy(12.dp), Alignment.CenterVertically) {
        Box(Modifier.size(48.dp).clip(RoundedCornerShape(8.dp)).background(MaterialTheme.colorScheme.surfaceContainerHigh)) { picture() }
        Column(Modifier.weight(1f)) {
            Text(name, style = MaterialTheme.typography.bodyMedium, maxLines = 1, overflow = TextOverflow.MiddleEllipsis)
            Small(text)
        }
        end()
    }
