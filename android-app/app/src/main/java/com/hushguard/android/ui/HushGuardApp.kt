package com.hushguard.android.ui

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.outlined.AccountCircle
import androidx.compose.material.icons.outlined.Add
import androidx.compose.material.icons.outlined.Alarm
import androidx.compose.material.icons.outlined.ArrowForward
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.History
import androidx.compose.material.icons.outlined.LocationOn
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.People
import androidx.compose.material.icons.outlined.Phone
import androidx.compose.material.icons.outlined.Policy
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.Shield
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.material.icons.outlined.VisibilityOff
import androidx.compose.material.icons.outlined.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Checkbox
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.rememberNavController
import com.hushguard.android.BuildConfig
import com.hushguard.android.ai.AudioFeatureExtractor
import com.hushguard.android.data.api.ContactDto
import com.hushguard.android.data.api.EmergencyDto
import com.hushguard.android.service.MonitorStateBus
import com.hushguard.android.service.MonitorStatus
import java.time.Instant
import java.time.format.DateTimeFormatter

@Composable
fun HushGuardApp(vm: HushGuardViewModel = viewModel(), verificationLinkToken: String? = null, onVerificationLinkHandled: () -> Unit = {}) {
    val state by vm.state.collectAsState()
    val nav = rememberNavController()
    LaunchedEffect(Unit) { vm.bootstrap() }
    val verificationLinkCoordinator = remember(vm) {
        EmailVerificationLinkCoordinator(vm.state) { token -> vm.verifyEmailFromLink(token) }
    }
    LaunchedEffect(verificationLinkToken, verificationLinkCoordinator) {
        val token = verificationLinkToken ?: return@LaunchedEffect
        verificationLinkCoordinator.handle(token)
        onVerificationLinkHandled()
    }
    LaunchedEffect(state.route) {
        if (state.route != "splash" && nav.currentDestination?.route != state.route) {
            nav.navigate(state.route) {
                popUpTo(nav.graph.startDestinationId) { inclusive = true }
                launchSingleTop = true
            }
        }
    }

    NavHost(navController = nav, startDestination = "splash") {
        composable("splash") { SplashScreen() }
        composable("onboarding") { OnboardingScreen(state, vm, nav) }
        composable("login") { LoginScreen(state, vm, nav) }
        composable("register") { RegisterScreen(state, vm, nav) }
        composable("verify") { VerifyEmailScreen(state, vm, nav) }
        composable("home") { HomeScreen(state, vm, nav) }
        composable("protection") { ProtectionScreen(state, vm, nav) }
        composable("emergency") { EmergencyScreen(state, vm, nav) }
        composable("contacts") { ContactsScreen(state, vm, nav) }
        composable("location") { LiveLocationScreen(state, vm, nav) }
        composable("history") { HistoryScreen(state, vm, nav) }
        composable("profile") { ProfileScreen(state, vm, nav) }
        composable("privacy") { PrivacyScreen(state, vm, nav) }
        composable("settings") { SettingsScreen(state, vm, nav) }
        composable("notifications") { NotificationsScreen(state, vm, nav) }
    }
}

@Composable
private fun SplashScreen() {
    Box(Modifier.fillMaxSize().padding(28.dp), contentAlignment = Alignment.Center) {
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Icon(Icons.Outlined.Shield, contentDescription = null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(58.dp))
            Spacer(Modifier.height(18.dp))
            Text("HUSHGUARD", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text("Private safety, built around you", color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(22.dp))
            CircularProgressIndicator()
        }
    }
}

@Composable
private fun OnboardingScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    Page("HushGuard", state, null) {
        Icon(Icons.Outlined.Shield, null, tint = MaterialTheme.colorScheme.primary, modifier = Modifier.size(46.dp))
        Text("A safety companion that keeps audio analysis on your phone.", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        Text("HushGuard monitors only after you turn protection on. Short audio windows are analyzed locally; raw microphone audio is not uploaded. Emergency events and location are sent only when the relevant consent or action is present.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        InfoCard("You stay in control", "Microphone monitoring has a persistent notification and an in-app stop control. Location sharing is optional and can be stopped at any time.")
        Button(onClick = { nav.navigate("register") }, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) { Text("Create an account") }
        OutlinedButton(onClick = { nav.navigate("login") }, modifier = Modifier.fillMaxWidth()) { Text("I already have an account") }
        PageMessage(state)
    }
}

@Composable
private fun LoginScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var email by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    Page("Sign in", state, { nav.popBackStack() }) {
        Text("Welcome back", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        Field("Email", email, { email = it }, keyboard = KeyboardType.Email)
        Field("Password", password, { password = it }, password = true)
        Button(onClick = { vm.login(email, password) }, enabled = !state.busy && email.isNotBlank() && password.isNotEmpty(), modifier = Modifier.fillMaxWidth()) { Text(if (state.busy) "Signing in…" else "Sign in") }
        TextButton(onClick = { nav.navigate("register") }) { Text("Create an account") }
        PageMessage(state)
    }
}

@Composable
private fun RegisterScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var name by rememberSaveable { mutableStateOf("") }
    var email by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    Page("Create account", state, { nav.popBackStack() }) {
        Text("Your account is private to you.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Field("Display name", name, { name = it })
        Field("Email", email, { email = it }, keyboard = KeyboardType.Email)
        Field("Password · 12–128 characters", password, { password = it }, password = true)
        Text("Use a unique password with at least three character types. The backend enforces its password policy.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Text("Registration sends a one-time email verification link. You can also enter the token manually if the link cannot open HushGuard.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Button(onClick = { vm.register(email, password, name) }, enabled = !state.busy && name.isNotBlank() && email.isNotBlank() && password.isNotEmpty(), modifier = Modifier.fillMaxWidth()) { Text(if (state.busy) "Creating…" else "Create account") }
        PageMessage(state)
    }
}

@Composable
private fun VerifyEmailScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var token by rememberSaveable(state.verificationToken) { mutableStateOf(state.verificationToken.orEmpty()) }
    Page("Verify email", state, null) {
        Text("Check your inbox", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        Text("Tap the verification link in your email to verify automatically. If the link does not open HushGuard, enter its one-time token below. The link expires at the time shown in the email and can only be used once.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Field("Verification token", token, { token = it })
        Button(onClick = { vm.verifyEmail(token) }, enabled = !state.busy && token.isNotBlank(), modifier = Modifier.fillMaxWidth()) { Text("Verify email") }
        OutlinedButton(onClick = vm::resendVerification, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) { Text("Resend verification email") }
        if (state.verificationToken != null) {
            OutlinedButton(onClick = { nav.navigate("login") }, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) { Text("Sign in to verify this email") }
        }
        PageMessage(state)
    }
}

@Composable
private fun HomeScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    LaunchedEffect(Unit) { vm.loadHome() }
    Page("HushGuard", state, null) {
        Text("Hello, ${state.user?.displayName ?: "there"}", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.SemiBold)
        MonitorStatusCard()
        val active = state.emergencies.firstOrNull { it.status == "OPEN" || it.status == "ACKNOWLEDGED" }
        if (active != null) EmergencyCard(active, onClick = { nav.navigate("history") })
        else InfoCard("No active emergency", "HushGuard has no open emergency events for this account.")
        Button(onClick = { nav.navigate("protection") }, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Shield, null); Spacer(Modifier.width(8.dp)); Text("Protection mode") }
        Button(onClick = { nav.navigate("emergency") }, colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error), modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Warning, null); Spacer(Modifier.width(8.dp)); Text("Emergency alert") }
        SectionTitle("Your safety")
        MenuButton(Icons.Outlined.People, "Trusted contacts", "${state.contacts.size} saved", onClick = { nav.navigate("contacts") })
        MenuButton(Icons.Outlined.LocationOn, "Live location", "View or share your current location", onClick = { nav.navigate("location") })
        MenuButton(Icons.Outlined.History, "Emergency history", "Review backend event status", onClick = { nav.navigate("history") })
        SectionTitle("Account")
        MenuButton(Icons.Outlined.AccountCircle, "Profile", "Personal details", onClick = { nav.navigate("profile") })
        MenuButton(Icons.Outlined.Policy, "Privacy and permissions", "Consent and retention controls", onClick = { nav.navigate("privacy") })
        MenuButton(Icons.Outlined.Notifications, "Notifications", "Registered device and delivery status", onClick = { nav.navigate("notifications") })
        MenuButton(Icons.Outlined.Settings, "Settings", "Permissions, backend and sign out", onClick = { nav.navigate("settings") })
        PageMessage(state)
    }
}

@Composable
private fun ProtectionScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    val context = LocalContext.current
    var consent by rememberSaveable { mutableStateOf(false) }
    var permissionError by rememberSaveable { mutableStateOf<String?>(null) }
    val monitorState = rememberMonitorState()
    LaunchedEffect(Unit) { vm.loadProtectionSettings() }
    val requestPermissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val microphone = result[Manifest.permission.RECORD_AUDIO] == true || androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.RECORD_AUDIO) == android.content.pm.PackageManager.PERMISSION_GRANTED
        val notifications = Build.VERSION.SDK_INT < 33 || result[Manifest.permission.POST_NOTIFICATIONS] == true || androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED
        if (microphone && notifications) { permissionError = null; vm.startMonitoring(consent) }
        else permissionError = "Microphone and visible notification permissions are required to start monitoring."
    }
    Page("Protection mode", state, { nav.popBackStack() }) {
        MonitorStatusCard(monitorState.first, monitorState.second)
        InfoCard("On-device audio", "The app analyzes overlapping 2-second windows at 16 kHz. Audio is not saved or uploaded. The model is imperfect (60.41% held-out accuracy); it is not a substitute for emergency services.")
        ConsentCheck("I understand the microphone will be active while protection is on, and I consent to this monitoring.", consent) { consent = it }
        if (monitorState.first == MonitorStatus.ACTIVE) {
            Button(onClick = vm::stopMonitoring, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)) { Text("Stop protection") }
        } else {
            Button(onClick = {
                if (!consent) permissionError = "Please provide explicit microphone consent first."
                else {
                    val requested = mutableListOf(Manifest.permission.RECORD_AUDIO)
                    if (Build.VERSION.SDK_INT >= 33) requested += Manifest.permission.POST_NOTIFICATIONS
                    requestPermissions.launch(requested.toTypedArray())
                }
            }, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) { Text("Start protection") }
        }
        SecretSosSettingsCard(state, vm)
        OutlinedButton(onClick = { openAppSettings(context) }, modifier = Modifier.fillMaxWidth()) { Text("Manage Android permissions") }
        Text("Background microphone access is only used by the visible foreground service started from this screen. Android shows a persistent notification with a stop action.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Text(permissionError ?: "", color = MaterialTheme.colorScheme.error)
        PageMessage(state)
    }
}

@Composable
private fun SecretSosSettingsCard(state: HushGuardUiState, vm: HushGuardViewModel) {
    var phraseInput by remember { mutableStateOf("") }
    var showPhrase by remember { mutableStateOf(false) }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), shape = RoundedCornerShape(18.dp)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Text("Secret SOS keyword (offline)", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(
                "Speak your private 2–4 word phrase while protection is active to start the 15-second emergency verification countdown. Speech recognition runs on-device via Vosk; your phrase and transcripts are never logged or uploaded.",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodySmall,
            )
            Text(
                if (state.secretSosPhraseConfigured) {
                    val statusLabel = if (state.secretSosEnabled) "Armed" else "Disabled"
                    "Status: $statusLabel · ${state.secretSosWordCount}-word phrase stored encrypted (hidden)"
                } else {
                    "Status: Not configured · save a 2–4 word phrase first"
                },
                style = MaterialTheme.typography.bodySmall,
                color = if (state.secretSosEnabled && state.secretSosPhraseConfigured) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Enable keyword detection", fontWeight = FontWeight.Medium)
                    Text("Uses the same active microphone stream", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Switch(
                    checked = state.secretSosEnabled,
                    enabled = !state.busy && (state.secretSosPhraseConfigured || state.secretSosEnabled),
                    onCheckedChange = { vm.setSecretSosEnabled(it) },
                )
            }
            OutlinedTextField(
                value = phraseInput,
                onValueChange = { phraseInput = it },
                label = { Text(if (state.secretSosPhraseConfigured) "Update secret phrase (2–4 words)" else "Secret phrase (2–4 words)") },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                visualTransformation = if (showPhrase) androidx.compose.ui.text.input.VisualTransformation.None else PasswordVisualTransformation(),
                trailingIcon = {
                    IconButton(onClick = { showPhrase = !showPhrase }) {
                        Icon(
                            imageVector = if (showPhrase) Icons.Outlined.VisibilityOff else Icons.Outlined.Visibility,
                            contentDescription = if (showPhrase) "Hide secret phrase" else "Show secret phrase",
                        )
                    }
                },
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = {
                        vm.saveSecretSosPhrase(phraseInput) {
                            phraseInput = ""
                            showPhrase = false
                        }
                    },
                    enabled = !state.busy && phraseInput.isNotBlank(),
                ) { Text("Save phrase") }
                if (state.secretSosPhraseConfigured) {
                    OutlinedButton(
                        onClick = {
                            phraseInput = ""
                            showPhrase = false
                            vm.clearSecretSosPhrase()
                        },
                        enabled = !state.busy,
                    ) { Text("Remove") }
                }
            }
        }
    }
}

@Composable
private fun EmergencyScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var confirmation by remember { mutableStateOf(false) }
    var withLocation by rememberSaveable { mutableStateOf(state.consents.any { it.consentType == "LIVE_LOCATION" && it.granted }) }
    var permissionError by rememberSaveable { mutableStateOf<String?>(null) }
    val context = LocalContext.current
    val locationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val granted = result[Manifest.permission.ACCESS_FINE_LOCATION] == true || result[Manifest.permission.ACCESS_COARSE_LOCATION] == true || graphHasLocationPermission(context)
        if (granted) { permissionError = null; vm.createManualEmergency(true) }
        else permissionError = "Location permission was not granted. The emergency event was not sent."
    }
    LaunchedEffect(Unit) { vm.loadPrivacy() }
    val canShareLocation = state.consents.any { it.consentType == "LIVE_LOCATION" && it.granted }
    Page("Emergency alert", state, { nav.popBackStack() }) {
        InfoCard("Manual SOS", "This sends an emergency event to the configured HushGuard backend. It does not contact police or dispatch emergency services.")
        if (canShareLocation) ConsentCheck("Include my current GPS location with this event", withLocation) { withLocation = it }
        else Text("Location will not be attached. Grant LIVE_LOCATION consent in Privacy if you want to share coordinates.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(permissionError.orEmpty(), color = MaterialTheme.colorScheme.error)
        Button(onClick = { confirmation = true }, colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error), modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Warning, null); Spacer(Modifier.width(8.dp)); Text("Send manual emergency alert") }
        state.emergencies.filter { it.status == "OPEN" || it.status == "ACKNOWLEDGED" }.forEach { event ->
            EmergencyCard(event) { nav.navigate("history") }
        }
        PageMessage(state)
    }
    if (confirmation) AlertDialog(
        onDismissRequest = { confirmation = false },
        title = { Text("Send emergency event?") },
        text = { Text("The backend will create a manual emergency record${if (withLocation && canShareLocation) " with your current GPS coordinates" else " without coordinates"}. Contact delivery depends on your configured, verified channels.") },
        confirmButton = { TextButton(onClick = {
            confirmation = false
            val includeLocation = withLocation && canShareLocation
            if (includeLocation && !graphHasLocationPermission(context)) locationPermission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
            else vm.createManualEmergency(includeLocation)
        }) { Text("Send event") } },
        dismissButton = { TextButton(onClick = { confirmation = false }) { Text("Cancel") } },
    )
}

@Composable
private fun ContactsScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var editor by remember { mutableStateOf<ContactDto?>(null) }
    var showEditor by remember { mutableStateOf(false) }
    var selectedVerification by remember { mutableStateOf<Pair<ContactDto, String>?>(null) }
    var verifyCode by rememberSaveable { mutableStateOf("") }
    LaunchedEffect(Unit) { vm.loadContacts() }
    Page("Trusted contacts", state, { nav.popBackStack() }) {
        Text("Enter a 10-digit Indian mobile number or choose another country code. SMS and email alerts are sent only after the contact verifies each selected channel.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Button(onClick = { editor = null; showEditor = true }, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.Add, null); Spacer(Modifier.width(8.dp)); Text("Add contact") }
        if (state.contacts.isEmpty()) InfoCard("No contacts yet", "Add a trusted contact, choose SMS and/or email, then ask them to verify each selected channel.")
        state.contacts.forEach { contact ->
            ContactCard(
                contact,
                onEdit = { editor = contact; showEditor = true },
                onDelete = { vm.deleteContact(contact.id) },
                onVerify = { channel -> selectedVerification = contact to channel; verifyCode = ""; vm.sendContactChallenge(contact.id, channel) },
            )
        }
        PageMessage(state)
    }
    if (showEditor) ContactEditorDialog(editor, onDismiss = { showEditor = false }) { name, phone, email, relationship, channels ->
        showEditor = false
        vm.saveContact(editor?.id, name, phone, email, relationship, channels)
    }
    selectedVerification?.let { (contact, channel) ->
        AlertDialog(
            onDismissRequest = { selectedVerification = null },
            title = { Text("Verify ${contact.displayName}") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("Enter the six-digit code delivered to this contact. Unconfigured providers will return an API error.")
                OutlinedTextField(verifyCode, { verifyCode = it.filter(Char::isDigit).take(6) }, label = { Text("Code") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number), singleLine = true)
                PageMessage(state)
            } },
            confirmButton = { TextButton(onClick = { selectedVerification = null; vm.verifyContact(contact.id, channel, verifyCode) }, enabled = verifyCode.length == 6) { Text("Verify") } },
            dismissButton = { TextButton(onClick = { selectedVerification = null }) { Text("Cancel") } },
        )
    }
}

@Composable
private fun ContactEditorDialog(contact: ContactDto?, onDismiss: () -> Unit, onSave: (String, String?, String?, String?, List<String>) -> Unit) {
    var name by rememberSaveable(contact?.id) { mutableStateOf(contact?.displayName.orEmpty()) }
    val initialPhone = remember(contact?.id) { PhoneNumberFormatter.fromE164(contact?.phoneNumberE164) }
    var countryRegion by rememberSaveable(contact?.id) { mutableStateOf(initialPhone.country.regionCode) }
    var phone by rememberSaveable(contact?.id) { mutableStateOf(initialPhone.nationalNumber) }
    var email by rememberSaveable(contact?.id) { mutableStateOf(contact?.email.orEmpty()) }
    var relation by rememberSaveable(contact?.id) { mutableStateOf(contact?.relationship.orEmpty()) }
    var sms by rememberSaveable(contact?.id) { mutableStateOf("sms" in contact?.notificationChannels.orEmpty()) }
    var emailChannel by rememberSaveable(contact?.id) { mutableStateOf("email" in contact?.notificationChannels.orEmpty()) }
    var showValidation by rememberSaveable(contact?.id) { mutableStateOf(false) }
    var formError by rememberSaveable(contact?.id) { mutableStateOf<String?>(null) }
    val country = PhoneNumberFormatter.countries.firstOrNull { it.regionCode == countryRegion } ?: PhoneNumberFormatter.defaultCountry
    val phoneResult = PhoneNumberFormatter.normalize(country, phone)
    val emailError = if (email.isNotBlank() && !android.util.Patterns.EMAIL_ADDRESS.matcher(email.trim()).matches()) "Enter a valid email address." else null
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(if (contact == null) "Add trusted contact" else "Edit trusted contact") },
        text = { Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Field("Name", name, { name = it })
            PhoneNumberField(
                country = country,
                phone = phone,
                onCountryChange = { countryRegion = it.regionCode },
                onPhoneChange = { phone = it },
                error = if (showValidation) phoneResult.error else null,
            )
            Text("India (+91) is selected by default. Choose a country and enter its national number; valid numbers are saved in E.164 format.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            Field("Email", email, { email = it }, keyboard = KeyboardType.Email)
            if (showValidation && emailError != null) Text(emailError, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
            Field("Relationship", relation, { relation = it })
            ConsentCheck("SMS", sms) { sms = it }
            ConsentCheck("Email", emailChannel) { emailChannel = it }
            Text("SMS requires a phone number; Email requires an email address. The contact must verify each selected channel before alerts can be delivered.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
            if (showValidation) formError?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
        } },
        confirmButton = { TextButton(onClick = {
            showValidation = true
            val validationError = when {
                name.isBlank() -> "Enter a name for this contact."
                phone.isBlank() && email.isBlank() -> "Add at least a phone number or email address."
                phoneResult.error != null -> null
                emailError != null -> null
                sms && phoneResult.e164 == null -> "Add a valid phone number to enable SMS."
                emailChannel && email.isBlank() -> "Add an email address to enable email alerts."
                sms.not() && emailChannel.not() -> "Choose SMS, Email, or both for this contact."
                else -> null
            }
            formError = validationError
            if (validationError == null && phoneResult.error == null && emailError == null && name.isNotBlank()) {
                onSave(name.trim(), phoneResult.e164, email.trim().takeIf(String::isNotBlank), relation.trim().takeIf(String::isNotBlank), buildList { if (sms) add("sms"); if (emailChannel) add("email") })
            }
        }) { Text("Save") } },
        dismissButton = { TextButton(onClick = onDismiss) { Text("Cancel") } },
    )
}

@Composable
private fun ContactCard(contact: ContactDto, onEdit: () -> Unit, onDelete: () -> Unit, onVerify: (String) -> Unit) {
    var confirmDelete by remember { mutableStateOf(false) }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(contact.displayName, fontWeight = FontWeight.SemiBold)
                    Text(contact.relationship ?: "Trusted contact", color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
                IconButton(onClick = onEdit) { Icon(Icons.Outlined.Edit, "Edit contact") }
                IconButton(onClick = { confirmDelete = true }) { Icon(Icons.Outlined.Delete, "Remove contact", tint = MaterialTheme.colorScheme.error) }
            }
            Text(listOfNotNull(contact.phoneNumberE164, contact.email).joinToString(" · "))
            Text("Channels: ${contact.notificationChannels.joinToString().ifBlank { "none" }} · Verified: ${contact.verifiedChannels.joinToString().ifBlank { "none" }}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            contact.notificationChannels.filter { it == "email" || it == "sms" }.filterNot { it in contact.verifiedChannels }.forEach { channel ->
                TextButton(onClick = { onVerify(channel) }) { Text("Send ${channel.uppercase()} verification code") }
            }
        }
    }
    if (confirmDelete) AlertDialog(onDismissRequest = { confirmDelete = false }, title = { Text("Remove contact?") }, text = { Text("This revokes their access to active shares and future alerts.") }, confirmButton = { TextButton(onClick = { confirmDelete = false; onDelete() }) { Text("Remove") } }, dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Cancel") } })
}

@Composable
private fun LiveLocationScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    val context = LocalContext.current
    var locationError by rememberSaveable { mutableStateOf<String?>(null) }
    var selectedEvent by rememberSaveable { mutableStateOf<String?>(null) }
    val selectedContacts = remember { mutableStateOf(setOf<String>()) }
    LaunchedEffect(Unit) { vm.loadLocation(); vm.loadPrivacy(); vm.loadContacts(); vm.loadEmergencies() }
    val liveConsent = state.consents.any { it.consentType == "LIVE_LOCATION" && it.granted }
    val activeEvents = state.emergencies.filter { it.status == "OPEN" || it.status == "ACKNOWLEDGED" }
    val eventId = selectedEvent ?: activeEvents.firstOrNull()?.id
    val eligibleContacts = state.contacts.filter { it.verifiedChannels.isNotEmpty() }
    val locationPermission = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val granted = result[Manifest.permission.ACCESS_FINE_LOCATION] == true || result[Manifest.permission.ACCESS_COARSE_LOCATION] == true
        if (granted) { locationError = null; vm.publishCurrentLocation() } else locationError = "Location permission was not granted."
    }
    val sharePermissions = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { result ->
        val hasLocation = result[Manifest.permission.ACCESS_FINE_LOCATION] == true || result[Manifest.permission.ACCESS_COARSE_LOCATION] == true || graphHasLocationPermission(context)
        val hasNotifications = Build.VERSION.SDK_INT < 33 || result[Manifest.permission.POST_NOTIFICATIONS] == true || androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED
        when {
            !hasLocation -> locationError = "Location permission was not granted; live sharing was not started."
            !hasNotifications -> locationError = "Notification permission is required to show the active sharing service."
            !liveConsent -> locationError = "Grant LIVE_LOCATION consent before sharing."
            eventId == null -> locationError = "An active emergency is required for event-scoped live sharing."
            else -> { locationError = null; vm.startLocationSharing(eventId, selectedContacts.value.toList(), 3600) }
        }
    }
    Page("Live location", state, { nav.popBackStack() }) {
        Text("Location is private by default. HushGuard sends coordinates only after LIVE_LOCATION consent and Android location permission.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        if (!liveConsent) InfoCard("Location sharing is off", "Grant LIVE_LOCATION in Privacy before HushGuard can upload coordinates.")
        Button(onClick = {
            if (!liveConsent) locationError = "Grant LIVE_LOCATION consent in Privacy first."
            else locationPermission.launch(arrayOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION))
        }, enabled = liveConsent && !state.busy, modifier = Modifier.fillMaxWidth()) { Icon(Icons.Outlined.LocationOn, null); Spacer(Modifier.width(8.dp)); Text("Get and share current GPS location") }
        state.location?.let { point ->
            InfoCard("Current shared point", "${point.latitude}, ${point.longitude}\nAccuracy ±${point.accuracyM} m\n${point.recordedAt}")
            TextButton(onClick = { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(point.mapsUrl))) }) { Text("Open location in Maps") }
        }
        if (activeEvents.isNotEmpty() && eligibleContacts.isNotEmpty()) {
            SectionTitle("Share during an emergency")
            activeEvents.forEach { event -> Row(verticalAlignment = Alignment.CenterVertically) { RadioButton(selected = eventId == event.id, onClick = { selectedEvent = event.id }); Text("${event.detection.riskLevel} · ${shortDate(event.occurredAt)}") } }
            eligibleContacts.forEach { contact -> ConsentCheck("${contact.displayName} · verified ${contact.verifiedChannels.joinToString()}", contact.id in selectedContacts.value) { checked ->
                selectedContacts.value = if (checked) selectedContacts.value + contact.id else selectedContacts.value - contact.id
            } }
            if (state.activeShare?.status == "ACTIVE") {
                InfoCard("Live share active", "Selected contacts can access this location while the backend share is active.")
                Button(onClick = { vm.stopLocationSharing(state.activeShare.id) }, modifier = Modifier.fillMaxWidth(), colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)) { Text("Stop sharing") }
            } else {
                Button(onClick = {
                    if (!liveConsent) locationError = "Grant LIVE_LOCATION consent first."
                    else if (eventId != null) {
                        val requested = mutableListOf(Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION)
                        if (Build.VERSION.SDK_INT >= 33) requested += Manifest.permission.POST_NOTIFICATIONS
                        sharePermissions.launch(requested.toTypedArray())
                    }
                }, enabled = state.activeShare?.status != "ACTIVE" && selectedContacts.value.isNotEmpty() && eventId != null, modifier = Modifier.fillMaxWidth()) { Text("Start 1-hour location share") }
            }
        } else InfoCard("No eligible share", "An active emergency and at least one verified contact are required to start event-scoped live sharing.")
        Text("Background tracking uses a visible location foreground service. On Android 11+, grant “Allow all the time” in system settings only if your deployment requires location access beyond the active service session.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text(locationError ?: "", color = MaterialTheme.colorScheme.error)
        PageMessage(state)
    }
}

@Composable
private fun HistoryScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    var resolving by remember { mutableStateOf<EmergencyDto?>(null) }
    var reason by rememberSaveable { mutableStateOf("Reached safety") }
    LaunchedEffect(Unit) { vm.loadEmergencies() }
    Page("Emergency history", state, { nav.popBackStack() }) {
        Text("Events are loaded from the backend. A saved event does not mean an external provider delivered an alert.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedButton(onClick = vm::loadEmergencies, enabled = !state.busy) { Text("Refresh history") }
        if (state.emergencies.isEmpty()) InfoCard("No emergency events", "No events have been returned for this account.")
        state.emergencies.forEach { event ->
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) { Text(event.detection.riskLevel, color = riskColor(event.detection.riskLevel), fontWeight = FontWeight.Bold); Spacer(Modifier.width(10.dp)); Text(event.status) }
                    Text(event.detection.classification.replace('_', ' ').replaceFirstChar(Char::uppercase), style = MaterialTheme.typography.titleMedium)
                    Text("${shortDate(event.occurredAt)} · ${event.source}", color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text("Score ${event.detection.riskScore} · ${event.detection.events.joinToString()}", style = MaterialTheme.typography.bodySmall)
                    event.location?.let { Text("Location: ${it.latitude}, ${it.longitude}") }
                    if (event.status == "OPEN" || event.status == "ACKNOWLEDGED") {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { resolving = event; reason = "Reached safety" }) { Text("Resolve") }
                            TextButton(onClick = { resolving = event; reason = "False alarm" }) { Text("Cancel event") }
                        }
                    }
                }
            }
        }
        PageMessage(state)
    }
    resolving?.let { event ->
        AlertDialog(onDismissRequest = { resolving = null }, title = { Text("Update emergency") }, text = { Column { Text("Reason"); Field("Reason", reason, { reason = it }) } }, confirmButton = { TextButton(onClick = { val cancel = reason.equals("False alarm", true); resolving = null; vm.resolveEmergency(event.id, reason, cancel) }) { Text("Confirm") } }, dismissButton = { TextButton(onClick = { resolving = null }) { Text("Keep open") } })
    }
}

@Composable
private fun ProfileScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    LaunchedEffect(Unit) { vm.loadProfile() }
    var name by rememberSaveable(state.profile?.displayName) { mutableStateOf(state.profile?.displayName.orEmpty()) }
    val initialPhone = remember(state.profile?.phoneNumberE164) { PhoneNumberFormatter.fromE164(state.profile?.phoneNumberE164) }
    var countryRegion by rememberSaveable(state.profile?.phoneNumberE164) { mutableStateOf(initialPhone.country.regionCode) }
    var phone by rememberSaveable(state.profile?.phoneNumberE164) { mutableStateOf(initialPhone.nationalNumber) }
    var showPhoneValidation by rememberSaveable { mutableStateOf(false) }
    val country = PhoneNumberFormatter.countries.firstOrNull { it.regionCode == countryRegion } ?: PhoneNumberFormatter.defaultCountry
    val phoneResult = PhoneNumberFormatter.normalize(country, phone)
    Page("Profile", state, { nav.popBackStack() }) {
        Text(state.user?.email ?: "", color = MaterialTheme.colorScheme.onSurfaceVariant)
        Text("Email verified: ${state.user?.emailVerified ?: false}")
        Field("Display name", name, { name = it })
        PhoneNumberField(country, phone, { countryRegion = it.regionCode }, { phone = it }, if (showPhoneValidation) phoneResult.error else null)
        Text("India (+91) is selected by default. Choose a country and enter its national number; valid numbers are saved in E.164 format.", color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodySmall)
        Button(onClick = {
            showPhoneValidation = true
            if (phoneResult.error == null && name.isNotBlank()) vm.saveProfile(name, phoneResult.e164)
        }, enabled = !state.busy && name.isNotBlank(), modifier = Modifier.fillMaxWidth()) { Text("Save profile") }
        PageMessage(state)
    }
}

@Composable
private fun PrivacyScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    LaunchedEffect(Unit) { vm.loadPrivacy() }
    var audioDays by rememberSaveable(state.privacy?.audioRetentionDays) { mutableStateOf(state.privacy?.audioRetentionDays?.toString() ?: "7") }
    var locationDays by rememberSaveable(state.privacy?.locationHistoryRetentionDays) { mutableStateOf(state.privacy?.locationHistoryRetentionDays?.toString() ?: "7") }
    val types = listOf("LIVE_LOCATION", "EMERGENCY_NOTIFICATIONS", "AUDIO_EVIDENCE", "PRIVACY_ANALYTICS")
    Page("Privacy & permissions", state, { nav.popBackStack() }) {
        Text("Each consent is recorded by the backend. Revoking LIVE_LOCATION stops active location sharing. Audio evidence is never uploaded by the monitor.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        types.forEach { type ->
            val current = state.consents.lastOrNull { it.consentType == type }?.granted ?: false
            ConsentSwitch(type.replace('_', ' ').lowercase().replaceFirstChar(Char::uppercase), current) { vm.setConsent(type, it) }
        }
        SectionTitle("Retention")
        Field("Audio evidence retention days (0–30)", audioDays, { audioDays = it.filter(Char::isDigit).take(2) }, keyboard = KeyboardType.Number)
        Field("Location history retention days (0–30)", locationDays, { locationDays = it.filter(Char::isDigit).take(2) }, keyboard = KeyboardType.Number)
        Button(onClick = { vm.updateRetention(audioDays.toIntOrNull() ?: 7, locationDays.toIntOrNull() ?: 7) }, enabled = !state.busy, modifier = Modifier.fillMaxWidth()) { Text("Save privacy settings") }
        PageMessage(state)
    }
}

@Composable
private fun NotificationsScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    LaunchedEffect(Unit) { vm.loadNotifications() }
    Page("Notifications", state, { nav.popBackStack() }) {
        Text("Push registration requires a deployment Firebase configuration file. Delivery status comes from backend records, not from this screen.", color = MaterialTheme.colorScheme.onSurfaceVariant)
        OutlinedButton(onClick = vm::loadNotifications) { Text("Refresh notification status") }
        if (state.notifications.isEmpty()) InfoCard("No notification records", "The backend has not returned notification records for this account.")
        state.notifications.forEach { item -> InfoCard("Notification", item.entries.joinToString(" · ") { "${it.key}: ${it.value}" }) }
        PageMessage(state)
    }
}

@Composable
private fun SettingsScreen(state: HushGuardUiState, vm: HushGuardViewModel, nav: NavHostController) {
    val context = LocalContext.current
    Page("Settings", state, { nav.popBackStack() }) {
        InfoCard("Backend", BuildConfig.API_BASE_URL.ifBlank { "Not configured for this release build." })
        InfoCard("App version", "${BuildConfig.VERSION_NAME} · API v1")
        MenuButton(Icons.Outlined.Lock, "Android permissions", "Review microphone, notification and location access", onClick = { openAppSettings(context) })
        MenuButton(Icons.Outlined.Policy, "Privacy controls", "Consent and retention", onClick = { nav.navigate("privacy") })
        MenuButton(Icons.Outlined.Notifications, "Notification status", "Backend delivery records", onClick = { nav.navigate("notifications") })
        OutlinedButton(onClick = vm::logout, modifier = Modifier.fillMaxWidth()) { Text("Sign out") }
        PageMessage(state)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun Page(title: String, state: HushGuardUiState, onBack: (() -> Unit)?, content: @Composable ColumnScope.() -> Unit) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(title) },
                navigationIcon = { if (onBack != null) IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, "Back") } },
            )
        },
        containerColor = MaterialTheme.colorScheme.background,
    ) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
            content = content,
        )
    }
}

@Composable
private fun Field(label: String, value: String, onChange: (String) -> Unit, keyboard: KeyboardType = KeyboardType.Text, password: Boolean = false) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        modifier = Modifier.fillMaxWidth(),
        singleLine = true,
        keyboardOptions = KeyboardOptions(keyboardType = keyboard),
        visualTransformation = if (password) PasswordVisualTransformation() else androidx.compose.ui.text.input.VisualTransformation.None,
    )
}

@Composable
private fun PhoneNumberField(
    country: PhoneCountry,
    phone: String,
    onCountryChange: (PhoneCountry) -> Unit,
    onPhoneChange: (String) -> Unit,
    error: String? = null,
) {
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Column(Modifier.width(112.dp)) {
            Text("Country code", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            var expanded by remember { mutableStateOf(false) }
            Box {
                OutlinedButton(onClick = { expanded = true }, modifier = Modifier.fillMaxWidth()) { Text(country.callingCode) }
                DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }) {
                    PhoneNumberFormatter.countries.forEach { option ->
                        DropdownMenuItem(
                            text = { Text("${option.name} (${option.callingCode})") },
                            onClick = { expanded = false; onCountryChange(option) },
                        )
                    }
                }
            }
        }
        OutlinedTextField(
            value = phone,
            onValueChange = onPhoneChange,
            label = { Text("Mobile number") },
            modifier = Modifier.weight(1f),
            singleLine = true,
            isError = error != null,
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
        )
    }
    if (error != null) Text(error, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun PageMessage(state: HushGuardUiState) {
    if (state.busy) Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) { CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp); Text("Working…") }
    state.message?.let { Text(it, color = MaterialTheme.colorScheme.primary) }
    state.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
}

@Composable
private fun InfoCard(title: String, body: String) {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), shape = RoundedCornerShape(18.dp)) {
        Column(Modifier.fillMaxWidth().padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
            Text(body, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}

@Composable
private fun MonitorStatusCard(status: MonitorStatus = rememberMonitorState().first, message: String = rememberMonitorState().second) {
    val color = when (status) { MonitorStatus.ACTIVE -> MaterialTheme.colorScheme.primary; MonitorStatus.ERROR -> MaterialTheme.colorScheme.error; else -> MaterialTheme.colorScheme.onSurfaceVariant }
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), border = BorderStroke(1.dp, color.copy(alpha = 0.35f))) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.Shield, null, tint = color, modifier = Modifier.size(28.dp))
            Spacer(Modifier.width(12.dp))
            Column { Text(if (status == MonitorStatus.ACTIVE) "Protection active" else "Protection off", fontWeight = FontWeight.SemiBold); Text(message, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        }
    }
}

@Composable
private fun rememberMonitorState(): Pair<MonitorStatus, String> {
    var status by remember { mutableStateOf(MonitorStateBus.status) }
    var message by remember { mutableStateOf(MonitorStateBus.message) }
    val listener = remember { { next: MonitorStatus, text: String -> status = next; message = text } }
    DisposableEffect(Unit) { MonitorStateBus.observe(listener); onDispose { MonitorStateBus.remove(listener) } }
    return status to message
}

@Composable
private fun EmergencyCard(event: EmergencyDto, onClick: () -> Unit) {
    Card(onClick = onClick, colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), border = BorderStroke(1.dp, riskColor(event.detection.riskLevel).copy(alpha = 0.5f))) {
        Row(Modifier.fillMaxWidth().padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Outlined.Alarm, null, tint = riskColor(event.detection.riskLevel))
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f)) { Text("${event.detection.riskLevel} · ${event.status}", fontWeight = FontWeight.Bold); Text("${event.detection.classification} · ${shortDate(event.occurredAt)}", color = MaterialTheme.colorScheme.onSurfaceVariant) }
            Icon(Icons.Outlined.ArrowForward, null)
        }
    }
}

@Composable
private fun MenuButton(icon: androidx.compose.ui.graphics.vector.ImageVector, title: String, subtitle: String, onClick: () -> Unit) {
    OutlinedButton(onClick = onClick, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(16.dp)) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, null, tint = MaterialTheme.colorScheme.primary)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.weight(1f), horizontalAlignment = Alignment.Start) { Text(title, fontWeight = FontWeight.SemiBold); Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
            Icon(Icons.Outlined.ArrowForward, null)
        }
    }
}

@Composable
private fun SectionTitle(title: String) { Text(title, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold) }

@Composable
private fun ConsentCheck(text: String, checked: Boolean, onChecked: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Checkbox(checked = checked, onCheckedChange = onChecked)
        Text(text, modifier = Modifier.weight(1f), color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun ConsentSwitch(title: String, checked: Boolean, onChecked: (Boolean) -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Text(title, fontWeight = FontWeight.Medium); Text("Backend-recorded consent", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant) }
        Switch(checked = checked, onCheckedChange = onChecked)
    }
    HorizontalDivider(color = MaterialTheme.colorScheme.surfaceVariant)
}

private fun riskColor(level: String) = when (level) {
    "CRITICAL", "HIGH" -> androidx.compose.ui.graphics.Color(0xFFFF6B73)
    "ELEVATED" -> androidx.compose.ui.graphics.Color(0xFFFFB454)
    else -> androidx.compose.ui.graphics.Color(0xFF72D7A5)
}

private fun shortDate(value: String): String = runCatching {
    DateTimeFormatter.ofPattern("MMM d, yyyy · HH:mm").withZone(java.time.ZoneId.systemDefault()).format(Instant.parse(value))
}.getOrDefault(value)

private fun openAppSettings(context: android.content.Context) {
    context.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.fromParts("package", context.packageName, null)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}

private fun graphHasLocationPermission(context: android.content.Context): Boolean =
    androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_FINE_LOCATION) == android.content.pm.PackageManager.PERMISSION_GRANTED ||
        androidx.core.content.ContextCompat.checkSelfPermission(context, Manifest.permission.ACCESS_COARSE_LOCATION) == android.content.pm.PackageManager.PERMISSION_GRANTED
