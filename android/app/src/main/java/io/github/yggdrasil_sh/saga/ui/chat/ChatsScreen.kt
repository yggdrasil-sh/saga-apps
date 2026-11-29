package io.github.yggdrasil_sh.saga.ui.chat

import io.github.yggdrasil_sh.saga.ui.theme.SagaIcons
import io.github.yggdrasil_sh.saga.ui.theme.SagaRadius
import io.github.yggdrasil_sh.saga.ui.theme.SagaIcon
import kotlinx.serialization.json.put
import io.github.yggdrasil_sh.saga.chat.quietly
import io.github.yggdrasil_sh.saga.chat.ChatStd
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.Badge
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.SwipeToDismissBox
import androidx.compose.material3.SwipeToDismissBoxValue
import androidx.compose.material3.rememberSwipeToDismissBoxState
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.VerticalDivider
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.key
import androidx.compose.runtime.movableContentOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.material3.IconButton
import androidx.compose.ui.semantics.selected
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.layout.isImeVisible
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.heading
import androidx.compose.material3.HorizontalDivider
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.foundation.shape.RoundedCornerShape
import io.github.yggdrasil_sh.saga.R
import io.github.yggdrasil_sh.saga.chat.ListPreviewLogic
import io.github.yggdrasil_sh.saga.chat.ChatDeleteLogic
import io.github.yggdrasil_sh.saga.chat.ChatSetup
import io.github.yggdrasil_sh.saga.chat.ChatSummary
import io.github.yggdrasil_sh.saga.data.SagaRepository
import io.github.yggdrasil_sh.saga.ui.common.Chrome
import io.github.yggdrasil_sh.saga.ui.common.SagaTopBar
import io.github.yggdrasil_sh.saga.ui.common.relativeTime
import io.github.yggdrasil_sh.saga.ui.nav.AppNavigator
import io.github.yggdrasil_sh.saga.ui.nav.Dest
import io.github.yggdrasil_sh.saga.ui.notifications.Avatar
import io.github.yggdrasil_sh.saga.util.UiText
import kotlinx.coroutines.launch

/**
 * Bereich Chats: Liste (neueste zuerst, Ungelesen-Zahl) und Unterhaltung. Breit: beides nebeneinander;
 * schmal: Liste bzw. Unterhaltung. Ohne Schluessel auf diesem Geraet zuerst die Einrichtung.
 */
@Composable
fun ChatsScreen(repo: SagaRepository, nav: AppNavigator, chrome: Chrome, chatId: Long?) {
    val svc = repo.chat
    val st by svc.state.collectAsState()
    LaunchedEffect(Unit) {
        // CH-07: gemerkte Vorschauen einmal lesen (eine Entschluesselung fuer alle Zeilen, nicht beim Scrollen)
        kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { svc.loadListPreviews(force = true) }
        svc.refresh()
        svc.loadChats()
    }
    LaunchedEffect(st) { if (st == ChatSetup.READY) svc.loadChats() }

    if (st != ChatSetup.READY) {
        Scaffold(topBar = { SagaTopBar(stringResource(R.string.chats), nav, chrome) }) { pad ->
            Box(Modifier.padding(pad).fillMaxSize()) { ChatSetupView(svc, st) { nav.push(io.github.yggdrasil_sh.saga.ui.nav.Dest.ChatDevices) } }
        }
        return
    }
    // Drehen wechselt zwischen ein- und zweispaltig: Unterhaltung samt Entwurf mitnehmen statt neu aufbauen (BUG-021)
    val conversation = remember { movableContentOf { id: Long, two: Boolean -> Conversation(repo, nav, id, twoPane = two) } }
    // CH-24: nach Mitteilungen fragt die Unterhaltung (erstes Oeffnen eines Chats mit Nachrichten bzw. nach dem ersten Senden);
    // Pruefer R5: ausserdem hier, sobald die Liste geladen und nicht leer ist (nie ueber dem leeren Zustand)
    val pChats by svc.chats.collectAsState()
    val pLoaded by svc.chatsLoaded.collectAsState()
    io.github.yggdrasil_sh.saga.ui.common.NotificationPermissionPrompt(
        ready = io.github.yggdrasil_sh.saga.ui.common.NotifPrompt.listMoment(pLoaded, pChats.size),
    )
    // A11Y-25: "Neuer Chat" auch aus dem leeren Detailbereich - derselbe Ablauf wie der Knopf der Liste
    val newChat = remember { mutableStateOf(false) }
    @OptIn(androidx.compose.foundation.layout.ExperimentalLayoutApi::class)
    val imeVisible = androidx.compose.foundation.layout.WindowInsets.isImeVisible
    var convFocused by remember { mutableStateOf(false) }
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val twoPane = maxWidth >= 720.dp
        val open: (Long) -> Unit = { id -> if (chatId == null) nav.push(Dest.Chat(id)) else { nav.pop(); nav.push(Dest.Chat(id)) } }
        if (twoPane) {
            // CH-14: Liste 320-360 dp, die Unterhaltung bekommt den Rest; tippt man im Chat (Tastatur offen), steht nur
            // die Unterhaltung. Die Liste bleibt dabei aufgebaut (Scrollstand, Suche), sie wird nur auf 0 dp gefaltet.
            val listW = io.github.yggdrasil_sh.saga.ui.nav.NavModel.chatListWidth(maxWidth.value).dp
            val hidden = io.github.yggdrasil_sh.saga.ui.nav.NavModel.chatListHidden(twoPane, chatId != null, imeVisible, convFocused)
            val reduced = io.github.yggdrasil_sh.saga.ui.theme.LocalReducedMotion.current
            val shownW by androidx.compose.animation.core.animateDpAsState(
                if (hidden) 0.dp else listW,
                if (reduced) androidx.compose.animation.core.snap() else io.github.yggdrasil_sh.saga.ui.theme.SagaMotion.current.defaultSpatial(),
                label = "chat-list",
            )
            Row(Modifier.fillMaxSize()) {
                Box(
                    Modifier.width(shownW).fillMaxHeight().clipToBounds()
                        .then(if (hidden) Modifier.clearAndSetSemantics {} else Modifier),
                ) {
                    Box(Modifier.wrapContentWidth(Alignment.Start, unbounded = true).width(listW).fillMaxHeight()) {
                        ChatList(repo, nav, chrome, chatId, open, showBack = chatId == null, newChatState = newChat)
                    }
                }
                if (shownW > 0.dp) VerticalDivider()
                Box(Modifier.weight(1f).fillMaxHeight().onFocusChanged { convFocused = it.hasFocus }) {
                    if (chatId != null) conversation(chatId, true)
                    else ChatPickEmpty(Modifier.align(Alignment.Center)) { newChat.value = true }
                }
            }
        } else if (chatId != null) {
            conversation(chatId, false)
        } else {
            ChatList(repo, nav, chrome, null, open, showBack = true, newChatState = newChat)
        }
    }
}

/** A11Y-25: leerer Detailbereich (zweispaltig, noch kein Chat gewaehlt) mit dem naechsten Schritt "Neuer Chat" */
@Composable
private fun ChatPickEmpty(modifier: Modifier = Modifier, onNewChat: () -> Unit) {
    Box(modifier.fillMaxWidth().verticalScroll(androidx.compose.foundation.rememberScrollState()), contentAlignment = Alignment.Center) {
        io.github.yggdrasil_sh.saga.ui.theme.SagaEmptyState(
            title = stringResource(R.string.r6_chat_pick_title),
            icon = SagaIcons.chats,
            text = stringResource(R.string.r6_chat_pick_text),
            action = {
                io.github.yggdrasil_sh.saga.ui.theme.SagaFilledTonalButton(onClick = onNewChat) {
                    SagaIcon(SagaIcons.plus, null, Modifier.size(18.dp))
                    androidx.compose.foundation.layout.Spacer(Modifier.width(8.dp))
                    Text(stringResource(R.string.chat_new))
                }
            },
        )
    }
}

@Composable
private fun ChatList(
    repo: SagaRepository, nav: AppNavigator, chrome: Chrome, selected: Long?, onOpen: (Long) -> Unit, showBack: Boolean,
    newChatState: androidx.compose.runtime.MutableState<Boolean> = remember { mutableStateOf(false) },
) {
    val svc = repo.chat
    val chats by svc.chats.collectAsState()
    val titles by svc.freeTitles.collectAsState()
    val loaded by svc.chatsLoaded.collectAsState()
    var newChat by newChatState
    var blocks by remember { mutableStateOf(false) }
    val fedV2 by svc.fed.supported.collectAsState()
    var showArchived by rememberSaveable { mutableStateOf(false) }
    var showHidden by rememberSaveable { mutableStateOf(false) }
    val hiddenN by svc.hiddenCount.collectAsState()
    val hiddenList by svc.hiddenChats.collectAsState()
    var query by rememberSaveable { mutableStateOf("") }               // wie iOS: Chats durchsuchen (Name)
    // beim Suchen auch die ausgeblendeten Chats durchsuchen
    LaunchedEffect(query.isNotBlank(), hiddenN) { if (query.isNotBlank() && hiddenN > 0 && svc.hiddenChats.value == null) quietly { svc.loadHidden() } }
    var refreshing by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val noBack = remember { AppNavigator() }                 // breite Ansicht: Liste ohne Zurueck-Pfeil
    // 2.4: Online-Status der Direkt-Chats in der Liste (nur solange die Liste sichtbar ist, hoechstens 30 Chats)
    val chatMe by svc.me.collectAsState()
    val presence by svc.presence.state.collectAsState()
    val watch = remember(chats, chatMe) {
        chats.filter { it.archived != true }.take(30).mapNotNull { io.github.yggdrasil_sh.saga.chat.PresenceWatchLogic.watchFor(chatMe, it) }.distinct()
    }
    PresenceWatch(svc.presence, "list", watch)
    val onlineOf = { c: ChatSummary -> io.github.yggdrasil_sh.saga.chat.ReceiptLogic.onlineFor(chatMe, c)?.let { presence[it]?.online } == true }
    Scaffold(
        topBar = {
            SagaTopBar(stringResource(R.string.chats), if (showBack) nav else noBack, chrome, actions = {
                // CH-08: Sperrliste im Ueberlaufmenue (vorher Knopf "Gesperrt" in der Kopfzeile der Liste - las sich wie ein Zustand)
                if (fedV2 == true) {
                    var more by remember { mutableStateOf(false) }
                    Box {
                        IconButton(onClick = { more = true }) { SagaIcon(SagaIcons.moreVert, stringResource(R.string.action_more)) }
                        DropdownMenu(expanded = more, onDismissRequest = { more = false }) {
                            DropdownMenuItem(text = { Text(stringResource(R.string.r1_blocked_people)) }, onClick = { more = false; blocks = true })
                        }
                    }
                }
            })
        },
        floatingActionButton = {
            // Bedienungshilfen: Knopf traegt seinen Namen selbst (TalkBack/uiautomator fanden ihn nicht, TT 2.4 P-12)
            io.github.yggdrasil_sh.saga.ui.common.LabeledFab(stringResource(R.string.chat_new), { newChat = true })
        },
    ) { pad ->
        PullToRefreshBox(
            isRefreshing = refreshing, onRefresh = { scope.launch { refreshing = true; svc.loadChats(); refreshing = false } },
            modifier = Modifier.padding(pad).fillMaxSize(),
        ) {
            LazyColumn(Modifier.fillMaxSize()) {
                item {
                    Row(Modifier.padding(horizontal = 16.dp, vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        SagaIcon(SagaIcons.lock, null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                        Text(
                            stringResource(R.string.chat_e2e), style = MaterialTheme.typography.labelMedium,
                            color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(start = 6.dp).weight(1f),
                        )
                        // 2.3: Sperrliste (Personen/Server anderer Instanzen) - CH-08: jetzt im Ueberlaufmenue der Titelleiste
                    }
                }
                // 2.1: archivierte Chats in einem eigenen, aufklappbaren Bereich unten (aeltere Server: alles wie bisher)
                // 2.3: Nachrichtenanfragen (Personen anderer Server, noch nicht angenommen) oben in eigenem Bereich
                // wie iOS: Suchfeld ueber der Liste (Name des Chats bzw. der Person)
                if (chats.isNotEmpty() || query.isNotEmpty()) item(key = "search") {
                    // Design 2: gefuelltes Suchfeld; R2c: Ecken 6 dp wie Web-Felder (--r-sm)
                    androidx.compose.material3.TextField(
                        value = query, onValueChange = { query = it.take(100) }, singleLine = true,
                        colors = androidx.compose.material3.TextFieldDefaults.colors(
                            focusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh, unfocusedContainerColor = MaterialTheme.colorScheme.surfaceContainerHigh,
                            focusedIndicatorColor = androidx.compose.ui.graphics.Color.Transparent, unfocusedIndicatorColor = androidx.compose.ui.graphics.Color.Transparent,
                        ),
                        placeholder = { Text(stringResource(R.string.chat_search_list)) },
                        leadingIcon = { SagaIcon(SagaIcons.search, null) },
                        trailingIcon = { if (query.isNotEmpty()) androidx.compose.material3.IconButton(onClick = { query = "" }) { SagaIcon(SagaIcons.x, stringResource(R.string.action_close)) } },
                        shape = MaterialTheme.shapes.small,
                        modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 6.dp),
                    )
                }
                val q = query.trim().lowercase()
                val nameOf0 = { c: ChatSummary -> titles[c.id]?.takeIf { c.kind == "free" } ?: svc.displayName(c) }
                val (activeAll, archived) = ChatDeleteLogic.split(if (q.isEmpty()) chats else chats.filter { nameOf0(it).lowercase().contains(q) })
                val requests = activeAll.filter { it.request }
                val active = activeAll.filter { !it.request }
                if (requests.isNotEmpty()) {
                    item(key = "requests-header") {
                        Text(
                            stringResource(R.string.fed_requests_n, requests.size), style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.primary, modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).semantics { heading() },
                        )
                    }
                    items(requests, key = { "q" + it.id }) { c ->
                        ChatListEntry(repo, c, svc.displayName(c), c.id == selected, onlineOf(c), onOpen, onDeleted = { if (c.id == selected) nav.top(Dest.Chats) })
                    }
                    item(key = "requests-end") { HorizontalDivider(Modifier.padding(vertical = 4.dp)) }
                }
                if (loaded && active.isEmpty() && archived.isEmpty()) {
                    // Design 2: freundlicher Leerzustand mit naechstem Schritt (Knopf "Neuer Chat" unten rechts)
                    // 2031: ein klarer Knopf zum naechsten Schritt (derselbe Ablauf wie "Neuer Chat" unten rechts)
                    item {
                        io.github.yggdrasil_sh.saga.ui.common.SagaLineEmptyState(
                            stringResource(R.string.chat_none), io.github.yggdrasil_sh.saga.ui.theme.SagaIcons.chats, text = stringResource(R.string.d2_chat_none_hint),
                            action = {
                                io.github.yggdrasil_sh.saga.ui.theme.SagaFilledTonalButton(onClick = { newChat = true }, modifier = Modifier.heightIn(min = 48.dp)) {
                                    SagaIcon(SagaIcons.plus, null, Modifier.size(18.dp))
                                    androidx.compose.foundation.layout.Spacer(Modifier.width(8.dp))
                                    Text(stringResource(R.string.chat_new))
                                }
                            },
                        )
                    }
                }
                val nameOf = { c: ChatSummary -> titles[c.id]?.takeIf { c.kind == "free" } ?: svc.displayName(c) }
                items(active, key = { it.id }) { c ->
                    ChatListEntry(repo, c, nameOf(c), c.id == selected, onlineOf(c), onOpen, onDeleted = { if (c.id == selected) nav.top(Dest.Chats) })
                }
                if (archived.isNotEmpty()) {
                    item(key = "archived-header") {
                        ArchivedHeader(archived.size, ChatDeleteLogic.archivedUnread(archived), showArchived) { showArchived = !showArchived }
                    }
                    if (showArchived) items(archived, key = { it.id }) { c ->
                        ChatListEntry(repo, c, nameOf(c), c.id == selected, onlineOf(c), onOpen, onDeleted = { if (c.id == selected) nav.top(Dest.Chats) })
                    }
                }
                // 2.5 (chathide1): "Ausgeblendet (n)" am Ende; beim Suchen werden sie mit durchsucht
                if (svc.std.hide && hiddenN > 0) {
                    item(key = "hidden-header") {
                        HiddenHeader(hiddenN, showHidden || q.isNotEmpty()) {
                            showHidden = !showHidden
                            if (showHidden) scope.launch { quietly { svc.loadHidden() } }
                        }
                    }
                    if (showHidden || q.isNotEmpty()) items(hiddenList.orEmpty().filter { q.isEmpty() || nameOf(it).lowercase().contains(q) }, key = { "h" + it.id }) { c ->
                        ChatListEntry(repo, c, nameOf(c), c.id == selected, false, onOpen, onDeleted = { if (c.id == selected) nav.top(Dest.Chats) })
                    }
                }
                item { Box(Modifier.size(88.dp)) }
            }
        }
    }
    if (newChat) NewChatDialog(repo, onDismiss = { newChat = false }) { id -> newChat = false; onOpen(id) }
    if (blocks) FedBlocksDialog(repo) { blocks = false }
}

/** Bereich "Archiviert (n)": aufklappbar, Zaehler der ungelesenen Nachrichten darin */
@Composable
private fun ArchivedHeader(count: Int, unread: Int, open: Boolean, onToggle: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp).clip(RoundedCornerShape(SagaRadius.md))
            .clickable(onClickLabel = stringResource(if (open) R.string.action_close else R.string.action_open), onClick = onToggle)
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SagaIcon(SagaIcons.archive, null, Modifier.size(22.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(
            stringResource(R.string.chatdel_archived_n, count), style = MaterialTheme.typography.titleSmall,
            modifier = Modifier.weight(1f).padding(start = 16.dp),
        )
        if (unread > 0) {
            val d = androidx.compose.ui.res.pluralStringResource(R.plurals.notifications_unread_n, unread, unread)
            Badge(Modifier.semantics { contentDescription = d }, containerColor = MaterialTheme.colorScheme.onSurfaceVariant, contentColor = MaterialTheme.colorScheme.surface) {
                Text(if (unread > 99) "99+" else "$unread")
            }
        }
        Icon(
            painterResource(if (open) SagaIcons.chevronUp else SagaIcons.chevronDown), null,
            Modifier.padding(start = 8.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/**
 * Eintrag der Chatliste mit Aktionen (2.1): Wischen nach links archiviert bzw. holt aus dem Archiv, langes Druecken
 * oeffnet das Menue (Archivieren, Chat löschen …). Aeltere Server: nur Antippen.
 */
@OptIn(ExperimentalFoundationApi::class, ExperimentalMaterial3Api::class)
@Composable
private fun ChatListEntry(repo: SagaRepository, c: ChatSummary, name: String, selected: Boolean, online: Boolean, onOpen: (Long) -> Unit, onDeleted: () -> Unit) {
    val svc = repo.chat
    val supported = ChatDeleteLogic.supported(c)
    var menu by remember { mutableStateOf(false) }
    var delete by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    val toggleArchive: () -> Unit = {
        val to = c.archived != true
        repo.launchAction {
            svc.archive(c.id, to)
            repo.notify(
                UiText.Res(if (to) R.string.chatdel_archived_done else R.string.chatdel_unarchived_done),
                UiText.Res(R.string.chatdel_undo),
            ) { repo.launchAction { svc.archive(c.id, !to) } }
        }
    }
    val row = @Composable {
        Box {
            val std = svc.std
            val anyAlltag = std.mute2 || std.chatPin || std.markUnread || (std.hide && c.canHide)
            ChatRow(repo, c, name, selected, online, onClick = { onOpen(c.id) }, onLongClick = if (supported || anyAlltag) ({ menu = true }) else null)
            DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                // 2.5 Chat-Alltag: Stummschalten (Dauer, Mitteilungen), Anheften, ungelesen, ausblenden
                AlltagMenuItems(repo, c) { menu = false }
                if (supported) DropdownMenuItem(
                    text = { Text(stringResource(if (c.archived == true) R.string.chatdel_unarchive else R.string.chatdel_archive)) },
                    leadingIcon = { Icon(painterResource(if (c.archived == true) SagaIcons.archiveOut else SagaIcons.archive), null) },
                    onClick = { menu = false; toggleArchive() },
                )
                if (supported) DropdownMenuItem(
                    text = { Text(stringResource(R.string.chatdel_delete), color = MaterialTheme.colorScheme.error) },
                    leadingIcon = { SagaIcon(SagaIcons.trash, null, tint = MaterialTheme.colorScheme.error) },
                    onClick = { menu = false; delete = true },
                )
            }
        }
    }
    if (!supported) {
        row()
    } else {
        // je Archiv-Zustand ein eigener Wisch-Zustand: der Eintrag wechselt danach den Bereich (anderer Platz in der
        // Liste); ein gespeicherter "weggewischt"-Zustand darf beim Wiederauftauchen nicht erneut ausloesen
        val state = key(c.archived == true) { rememberSwipeToDismissBoxState() }
        SwipeToDismissBox(
            state = state,
            enableDismissFromStartToEnd = false,
            onDismiss = {
                // sofort zurueckschnappen (vor der Antwort des Servers, die den Eintrag verschiebt), dann ausfuehren
                scope.launch { state.snapTo(SwipeToDismissBoxValue.Settled) }
                toggleArchive()
            },
            backgroundContent = {
                Row(
                    Modifier.fillMaxSize().padding(horizontal = 8.dp).clip(RoundedCornerShape(SagaRadius.md))
                        .background(MaterialTheme.colorScheme.surfaceContainerHigh).padding(horizontal = 20.dp),
                    verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.End,
                ) {
                    Text(
                        stringResource(if (c.archived == true) R.string.chatdel_unarchive else R.string.chatdel_archive),
                        color = MaterialTheme.colorScheme.onSurface, style = MaterialTheme.typography.labelLarge,
                    )
                    Icon(
                        painterResource(if (c.archived == true) SagaIcons.archiveOut else SagaIcons.archive), null,
                        Modifier.padding(start = 8.dp), tint = MaterialTheme.colorScheme.onSurface,
                    )
                }
            },
        ) { Box(Modifier.background(MaterialTheme.colorScheme.surface)) { row() } }
    }
    if (delete) {
        DeleteChatDialog(repo, c, name, onDismiss = { delete = false }, onDone = { delete = false; onDeleted() }) { all, leave ->
            svc.deleteChat(c.id, all, leave)
        }
    }
}

@OptIn(ExperimentalFoundationApi::class)
@Composable
private fun ChatRow(repo: SagaRepository, c: ChatSummary, name: String, selected: Boolean, online: Boolean, onClick: () -> Unit, onLongClick: (() -> Unit)? = null) {
    val nowSec = System.currentTimeMillis() / 1000.0
    val mutedNow = ChatStd.mutedNow(c, nowSec)
    val kindLabel = when (c.kind) {
        "group" -> stringResource(R.string.chat_kind_group)
        "page" -> stringResource(R.string.chat_kind_page)
        "free" -> stringResource(R.string.chat_kind_free)
        else -> stringResource(R.string.chat_kind_dm)
    }
    val unread = c.unread > 0
    val strong = unread && !mutedNow
    // CH-07: letzte Nachricht aus dem lokalen Stand ("Du: …", "Name: …", "Foto" …); ohne Stand die Art des Chats
    val previews by repo.chat.listPreviews.collectAsState()
    val pvMode by repo.chat.listPreviewMode.collectAsState()
    val pv = previews[c.id]?.takeIf { ListPreviewLogic.valid(it, c, nowSec) }
    val pvLabels = listPreviewLabels()
    val res = androidx.compose.ui.platform.LocalResources.current
    // 2382: Anruf mit Ergebnis wie im Chat ("Verpasster Anruf (Nicht stoeren)", "Anruf abgelehnt", "Anruf · 1:05" …)
    val pvText = remember(pv, pvMode, pvLabels, res) {
        pv?.let { ListPreviewLogic.render(it, pvMode, pvLabels, ListPreviewLogic.callText(it)?.asString(res)) }
    }
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 1.dp).clip(RoundedCornerShape(SagaRadius.md))
            .background(if (selected) MaterialTheme.colorScheme.secondaryContainer else androidx.compose.ui.graphics.Color.Transparent)
            .combinedClickable(
                onClick = onClick, onLongClick = onLongClick,
                onLongClickLabel = if (onLongClick != null) stringResource(R.string.chatdel_actions) else null,
            ).padding(horizontal = 10.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        // 2.6 (2029-7): eigener Status des Gegenuebers (Abzeichen am Profilbild + Name fuer Bedienungshilfen)
        val stAll by repo.chat.presence.statuses.collectAsState()
        val stMe by repo.chat.me.collectAsState()
        val peerSt = io.github.yggdrasil_sh.saga.chat.UserStatusLogic.visible(
            io.github.yggdrasil_sh.saga.chat.PresenceWatchLogic.watchFor(stMe, c)?.let { stAll[it] },
        )
        val peerStText = peerStatusText(peerSt, withText = false)
        // Design 2: groesserer Profilkreis in der Tonfarbe der Person bzw. Gruppe
        WithStatusBadge(peerSt, online) {
            // 2.5 (groupinfo2): Gruppenbild freier Gruppen
            GroupAvatar(repo, c, name, 52.dp)
        }
        Column(Modifier.weight(1f).padding(start = 14.dp)) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
              Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    name.ifEmpty { kindLabel }, style = MaterialTheme.typography.titleMedium,
                    fontWeight = if (strong) FontWeight.Bold else FontWeight.Medium,
                    maxLines = 1, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false).then(
                        if (peerStText.isNotEmpty()) Modifier.semantics { contentDescription = name.ifEmpty { kindLabel } + ", " + peerStText } else Modifier,
                    ),
                )
                // 2.5 (chatpin1): angeheftet
                if (c.pinned) SagaIcon(SagaIcons.pin, stringResource(R.string.std_pinned), Modifier.padding(start = 4.dp).size(16.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
                if (mutedNow) {
                    val d = muteLabel(c, nowSec)
                    SagaIcon(SagaIcons.bellOff, d, Modifier.padding(start = 4.dp).size(16.dp),
                        tint = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
              }
                // Zeit rechts oben: heute Uhrzeit, diese Woche Wochentag, sonst Datum (Bildschirmleser: "vor 2 Minuten")
                c.lastAt?.let { at ->
                    val rel = relativeTime(at)
                    Text(
                        ChatDesign.listTime((at * 1000).toLong(), locale = io.github.yggdrasil_sh.saga.ui.common.appLocale()), style = MaterialTheme.typography.labelMedium,
                        color = if (strong) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                        fontWeight = if (strong) FontWeight.SemiBold else FontWeight.Normal, maxLines = 1,
                        modifier = Modifier.padding(start = 8.dp).semantics { contentDescription = rel },
                    )
                }
            }
            // 2.3: Person eines anderen Servers - Anfrage/Direkt, Herkunft, schreibgeschuetzt
            // Gruppe/Seiten-Chat ueber Servergrenzen (E5): Art, Mitgliederzahl, Heim (wenn anderer Server)
            // R5-Nachbesserung: ungelesen ohne lokale Vorschau -> "Neue Nachricht" / "3 neue Nachrichten" (fett), nicht die Chat-Art
            val markOnly = ChatStd.unreadDot(c) && c.unread <= 1 && c.lastRead >= c.lastSeq
            val newN = if (pvText == null) ListPreviewLogic.newCount(c.unread, markOnly) else null
            val newText = newN?.let { androidx.compose.ui.res.pluralStringResource(R.plurals.r5f_new_n, it, it) }
            val sub = if (c.remote && (c.request || (pvText == null && newText == null))) {
                (if (c.request) stringResource(R.string.fed_request_chip) else kindLabel) +
                    (if (c.kind == "dm") (c.peer?.host ?: c.home)?.let { " · $it" }.orEmpty()
                    else " · " + androidx.compose.ui.res.pluralStringResource(R.plurals.fed_people_n, c.memberCount, c.memberCount) +
                        (c.home?.takeIf { !c.homeSelf }?.let { " · $it" }.orEmpty())) +
                    (if (c.readonly) " · " + stringResource(R.string.fed_readonly_chip) else "")
            } else if (pvText != null) {
                pvText
            } else if (newText != null) {
                newText
            } else if (c.kind != "dm" && c.memberCount > 0) {
                kindLabel + " · " + androidx.compose.ui.res.pluralStringResource(R.plurals.fed_people_n, c.memberCount, c.memberCount)
            } else kindLabel
            Row(Modifier.padding(top = 2.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    sub, style = MaterialTheme.typography.bodyMedium,
                    fontWeight = if (newText != null && sub == newText && strong) FontWeight.SemiBold else null,
                    color = if (newText != null && sub == newText && strong) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis, modifier = Modifier.weight(1f),
                )
                if (unread) {
                    val d = androidx.compose.ui.res.pluralStringResource(R.plurals.notifications_unread_n, c.unread, c.unread)
                    // 2.5 (markunread1): nur markiert (keine neuen) -> Punkt ohne Zahl
                    val dotOnly = ChatStd.unreadDot(c) && c.unread <= 1 && c.lastRead >= c.lastSeq
                    Badge(
                        Modifier.padding(start = 8.dp).semantics { contentDescription = d },
                        containerColor = if (mutedNow) MaterialTheme.colorScheme.onSurfaceVariant else MaterialTheme.colorScheme.primary,
                        contentColor = if (mutedNow) MaterialTheme.colorScheme.surface else MaterialTheme.colorScheme.onPrimary,
                    ) { if (!dotOnly) Text(if (c.unread > 99) "99+" else "${c.unread}", style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 2.dp)) }
                }
            }
        }
    }
}

/** CH-07: uebersetzte Texte der Listen-Vorschau */
@Composable
fun listPreviewLabels(): ListPreviewLogic.Labels {
    val you = stringResource(R.string.r1_bubble_you)
    val msg = stringResource(R.string.r5_pv_message)
    val photo = stringResource(R.string.r5_pv_photo)
    val video = stringResource(R.string.r5_pv_video)
    val voice = stringResource(R.string.r5_pv_voice)
    val voiceDur = stringResource(R.string.r5_pv_voice_dur, "%1\$s")
    val file = stringResource(R.string.r5_pv_file)
    val call = stringResource(R.string.r5_pv_call)
    val vcall = stringResource(R.string.r5_pv_video_call)
    val missed = stringResource(R.string.r5_pv_missed)
    val vmissed = stringResource(R.string.r5_pv_missed_video)
    val page = stringResource(R.string.r5_pv_page)
    return remember(you, msg, photo, video, voice, voiceDur, file, call, vcall, missed, vmissed, page) {
        ListPreviewLogic.Labels(you, msg, photo, video, voice, voiceDur, file, call, vcall, missed, vmissed, page)
    }
}

/** Bereich "Ausgeblendet (n)" (aufklappbar) */
@Composable
private fun HiddenHeader(count: Int, open: Boolean, onToggle: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().padding(horizontal = 8.dp, vertical = 4.dp).clip(RoundedCornerShape(SagaRadius.md))
            .clickable(onClickLabel = stringResource(if (open) R.string.action_close else R.string.action_open), onClick = onToggle)
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        SagaIcon(SagaIcons.eyeOff, null, Modifier.size(22.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(stringResource(R.string.std_hidden_n, count), style = MaterialTheme.typography.titleSmall, modifier = Modifier.weight(1f).padding(start = 16.dp))
        Icon(painterResource(if (open) SagaIcons.chevronUp else SagaIcons.chevronDown), null, Modifier.padding(start = 8.dp), tint = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** "Stumm bis …" / "Stummgeschaltet" bzw. Mitteilungsart */
@Composable
fun muteLabel(c: ChatSummary, nowSec: Double): String = when (val st = ChatStd.muteState(c, nowSec)) {
    ChatStd.MuteState.Always -> stringResource(R.string.std_muted)
    is ChatStd.MuteState.Until -> stringResource(
        R.string.std_muted_until,
        java.time.Instant.ofEpochSecond(st.epochSec).atZone(java.time.ZoneId.systemDefault())
            .format(java.time.format.DateTimeFormatter.ofLocalizedDateTime(java.time.format.FormatStyle.SHORT).withLocale(io.github.yggdrasil_sh.saga.ui.common.appLocale())),
    )
    ChatStd.MuteState.Off -> when (c.notify) {
        "mentions" -> stringResource(R.string.std_notify_mentions_short)
        "none" -> stringResource(R.string.std_notify_off_short)
        else -> stringResource(R.string.chat_mute)
    }
}

/**
 * 2.5 Chat-Alltag (mute2, chatpin1, markunread1, chathide1): Eintraege fuer Chat-Menues (Liste und Unterhaltung).
 * Stummschalten als Untermenue (Dauer + Mitteilungen); ohne mute2 der alte Schalter.
 */
@Composable
fun AlltagMenuItems(repo: SagaRepository, c: ChatSummary, onPatched: (ChatSummary) -> Unit = {}, muteOnly: Boolean = false, inline: Boolean = false, close: () -> Unit) {
    val svc = repo.chat
    val std = svc.std
    val nowSec = System.currentTimeMillis() / 1000.0
    var sub by remember { mutableStateOf(false) }
    val go: (kotlinx.serialization.json.JsonObject) -> Unit = { b ->
        close()
        repo.launchAction { onPatched(svc.patchChat(c.id, b)) }
    }
    val muteOptions = @Composable {
            val now = System.currentTimeMillis() / 1000
            if (ChatStd.mutedNow(c, nowSec)) DropdownMenuItem(text = { Text(stringResource(R.string.std_mute_off)) }, onClick = {
                sub = false; go(kotlinx.serialization.json.buildJsonObject { put("muted_until", 0) })
            })
            listOf(
                ChatStd.MuteFor.HOUR to R.string.std_mute_1h, ChatStd.MuteFor.HOURS8 to R.string.std_mute_8h,
                ChatStd.MuteFor.WEEK to R.string.std_mute_week, ChatStd.MuteFor.ALWAYS to R.string.std_mute_always,
            ).forEach { (d, label) ->
                DropdownMenuItem(text = { Text(stringResource(label)) }, onClick = {
                    sub = false; go(kotlinx.serialization.json.buildJsonObject { put("muted_until", ChatStd.mutedUntil(d, now)) })
                })
            }
            HorizontalDivider()
            Text(stringResource(R.string.std_notify), style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 12.dp, vertical = 4.dp))
            // CH-25: Auswahl als Radio-Gruppe (vorher Text-Haekchen "✓ ", fuer Screenreader keine Auswahl)
            Column(Modifier.selectableGroup()) {
                listOf("all" to R.string.std_notify_all, "mentions" to R.string.std_notify_mentions, "none" to R.string.std_notify_none).forEach { (v, label) ->
                    val on = (c.notify ?: "all") == v
                    DropdownMenuItem(
                        text = { Text(stringResource(label)) },
                        leadingIcon = { androidx.compose.material3.RadioButton(selected = on, onClick = null) },
                        onClick = { sub = false; go(kotlinx.serialization.json.buildJsonObject { put("notify", v) }) },
                        modifier = Modifier.semantics {
                            selected = on
                            role = androidx.compose.ui.semantics.Role.RadioButton
                        },
                    )
                }
            }
    }
    if (std.mute2 && inline) {
        // CH-10 (Chat-Info): Dauer und Mitteilungen direkt, ohne Untermenue
        muteOptions()
    } else if (std.mute2) {
        DropdownMenuItem(
            text = { Text(muteLabel(c, nowSec) + " …") },
            leadingIcon = { SagaIcon(if (ChatStd.mutedNow(c, nowSec)) SagaIcons.bellOff else SagaIcons.bell, null) },
            onClick = { sub = true },
        )
        DropdownMenu(expanded = sub, onDismissRequest = { sub = false }) { muteOptions() }
    }
    // CH-10: Chat-Info/Unterhaltung - nur Stummschalten (Anheften usw. stehen am Eintrag der Chat-Liste)
    if (muteOnly) return
    if (std.chatPin) DropdownMenuItem(text = { Text(stringResource(if (c.pinned) R.string.std_chat_unpin else R.string.std_chat_pin)) }, leadingIcon = { SagaIcon(SagaIcons.pin, null) }, onClick = {
        go(kotlinx.serialization.json.buildJsonObject { put("pinned", !c.pinned) })
    })
    if (std.markUnread && c.unread == 0 && !c.unreadMark) DropdownMenuItem(text = { Text(stringResource(R.string.std_mark_unread)) }, leadingIcon = { SagaIcon(SagaIcons.dot, null) }, onClick = {
        go(kotlinx.serialization.json.buildJsonObject { put("unread_mark", true) })
    })
    if (std.hide && c.canHide) DropdownMenuItem(text = { Text(stringResource(if (c.hidden) R.string.std_unhide else R.string.std_hide)) }, onClick = {
        close()
        repo.launchAction {
            onPatched(svc.patchChat(c.id, kotlinx.serialization.json.buildJsonObject { put("hidden", !c.hidden) }))
            if (!c.hidden) repo.notify(UiText.Res(R.string.std_hidden_done))
        }
    })
}
