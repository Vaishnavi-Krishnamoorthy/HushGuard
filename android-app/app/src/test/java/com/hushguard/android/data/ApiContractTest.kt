package com.hushguard.android.data

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.hushguard.android.data.api.ContactDto
import com.hushguard.android.data.api.ContactRequest
import com.hushguard.android.data.api.DetectionDto
import com.hushguard.android.data.api.EmergencyCreateRequest
import com.hushguard.android.data.api.HushGuardApi
import com.hushguard.android.data.api.LoginRequest
import com.hushguard.android.data.api.VerifyEmailRequest
import com.hushguard.android.data.repository.parseCurrentLocationResponse
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

class ApiContractTest {
    @Test
    fun emailVerificationAndResendUseDocumentedAuthenticatedRoutes() = runBlocking {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"verified":true,"message":"Email verified."}
            """.trimIndent()))
            server.enqueue(MockResponse().setResponseCode(202).setBody("""
                {"status":"sent","message":"Verification email sent."}
            """.trimIndent()))
            val api = api(server)

            assertTrue(api.verifyEmail(VerifyEmailRequest("one-time-test-token")).verified)
            assertEquals("sent", api.resendVerification().status)

            val verify = server.takeRequest()
            assertEquals("POST", verify.method)
            assertEquals("/api/v1/auth/verify-email", verify.path)
            assertEquals(setOf("token"), JsonParser.parseString(verify.body.readUtf8()).asJsonObject.keySet())
            val resend = server.takeRequest()
            assertEquals("POST", resend.method)
            assertEquals("/api/v1/auth/resend-verification", resend.path)
            assertEquals(0L, resend.body.size)
        }
    }

    @Test
    fun loginPostsTheDocumentedJsonRequestToAuthEndpoint() = runBlocking {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"access_token":"access","refresh_token":"refresh","token_type":"bearer","expires_in":900}
            """.trimIndent()))
            val api = api(server)

            api.login(LoginRequest("person@example.test", "correct horse"))

            val request = server.takeRequest()
            assertEquals("POST", request.method)
            assertEquals("/api/v1/auth/login", request.path)
            val json = JsonParser.parseString(request.body.readUtf8()).asJsonObject
            assertEquals(setOf("email", "password"), json.keySet())
            assertEquals("person@example.test", json.get("email").asString)
        }
    }

    @Test
    fun trustedContactsAreFetchedAndWrittenThroughBackendEndpoints() = runBlocking {
        MockWebServer().use { server ->
            server.enqueue(MockResponse().setResponseCode(200).setBody("""
                {"items":[{"id":"contact-1","display_name":"Sam","notification_channels":["email"],"verified_channels":["email"]}],"page":1,"page_size":25,"total":1}
            """.trimIndent()))
            server.enqueue(MockResponse().setResponseCode(201).setBody("""
                {"id":"contact-2","display_name":"Alex","notification_channels":["email"],"verified_channels":[]}
            """.trimIndent()))
            val api = api(server)

            val contacts = api.contacts()
            val created: ContactDto = api.createContact(ContactRequest("Alex", null, "alex@example.test", null, listOf("email")))

            assertEquals("Sam", contacts.items.single().displayName)
            assertEquals("Alex", created.displayName)
            assertEquals("GET", server.takeRequest().method)
            val create = server.takeRequest()
            assertEquals("POST", create.method)
            assertEquals("/api/v1/contacts", create.path)
            assertEquals("Alex", JsonParser.parseString(create.body.readUtf8()).asJsonObject.get("display_name").asString)
        }
    }

    @Test
    fun emergencyRequestSerializesOnlyContractFieldsAndLocationIsOptional() {
        val request = EmergencyCreateRequest(
            sourceEventId = "event-1",
            occurredAt = "2026-12-06T08:00:00Z",
            detection = DetectionDto("2026-12-06T08:00:00Z", "manual_sos", 1f, 1f, "CRITICAL", listOf("manual_sos"), "user-initiated"),
        )
        val json = JsonParser.parseString(Gson().toJson(request)).asJsonObject

        assertEquals(setOf("source", "source_event_id", "occurred_at", "detection"), json.keySet())
        assertEquals("mobile_app", json.get("source").asString)
        assertTrue(json.getAsJsonObject("detection").has("risk_score"))
        assertNull(parseCurrentLocationResponse(null))
        assertNull(parseCurrentLocationResponse(""))
    }

    @Test
    fun currentLocationAcceptsTheUnwrappedContractResponse() {
        val point = parseCurrentLocationResponse("""
            {"id":"point-1","latitude":12.97,"longitude":77.59,"accuracy_m":8.5,"recorded_at":"2026-12-06T08:00:00Z","maps_url":"https://maps.google.com/?q=12.97,77.59"}
        """.trimIndent())

        assertNotNull(point)
        assertEquals("point-1", point!!.id)
        assertEquals(12.97, point.latitude, 0.0001)
    }

    @Test
    fun currentLocationAlsoHandlesNoLocationContractEnvelope() {
        assertNull(parseCurrentLocationResponse("""{"location":null}"""))
    }

    private fun api(server: MockWebServer): HushGuardApi = Retrofit.Builder()
        .baseUrl(server.url("/"))
        .addConverterFactory(GsonConverterFactory.create(Gson()))
        .build()
        .create(HushGuardApi::class.java)
}
