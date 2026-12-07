package com.hridayc.simpleink.auth

import android.content.Context
import androidx.credentials.ClearCredentialStateRequest
import androidx.credentials.CredentialManager
import androidx.credentials.CustomCredential
import androidx.credentials.GetCredentialRequest
import androidx.credentials.exceptions.GetCredentialCancellationException
import androidx.credentials.exceptions.GetCredentialException
import androidx.credentials.exceptions.NoCredentialException
import com.google.android.libraries.identity.googleid.GetGoogleIdOption
import com.google.android.libraries.identity.googleid.GetSignInWithGoogleOption
import com.google.android.libraries.identity.googleid.GoogleIdTokenCredential
import com.hridayc.simpleink.BuildConfig

/**
 * Official Android Credential Manager Sign in with Google helper.
 * Requests an OIDC ID token for verification by SimpleInk's /api/auth/google endpoint.
 */
object GoogleAuthHelper {

    suspend fun requestGoogleIdToken(activityContext: Context): Result<String> {
        val webClientId = BuildConfig.GOOGLE_WEB_CLIENT_ID.trim()
        if (webClientId.isEmpty()) {
            return Result.failure(
                IllegalStateException("Google OAuth Web Client ID is not configured in gradle.properties."),
            )
        }

        val credentialManager = CredentialManager.create(activityContext)

        // Primary flow: explicit "Sign in with Google" sheet (works even on first sign-in)
        val signInOption = GetSignInWithGoogleOption.Builder(webClientId)
            .build()
        val request = GetCredentialRequest.Builder()
            .addCredentialOption(signInOption)
            .build()

        return try {
            val response = credentialManager.getCredential(
                context = activityContext,
                request = request,
            )
            extractGoogleIdToken(response.credential)
        } catch (_: GetCredentialCancellationException) {
            Result.failure(Exception("Sign-in cancelled."))
        } catch (_: NoCredentialException) {
            // Fallback to GetGoogleIdOption with filterByAuthorizedAccounts = false
            try {
                val fallbackOption = GetGoogleIdOption.Builder()
                    .setFilterByAuthorizedAccounts(false)
                    .setServerClientId(webClientId)
                    .setAutoSelectEnabled(false)
                    .build()
                val fallbackReq = GetCredentialRequest.Builder()
                    .addCredentialOption(fallbackOption)
                    .build()
                val fallbackResp = credentialManager.getCredential(
                    context = activityContext,
                    request = fallbackReq,
                )
                extractGoogleIdToken(fallbackResp.credential)
            } catch (exc: Exception) {
                Result.failure(Exception(exc.localizedMessage ?: "No Google account available on this device."))
            }
        } catch (exc: GetCredentialException) {
            Result.failure(Exception(exc.errorMessage?.toString() ?: exc.localizedMessage ?: "Google sign-in failed."))
        } catch (exc: Exception) {
            Result.failure(Exception(exc.localizedMessage ?: "Google sign-in failed."))
        }
    }

    private fun extractGoogleIdToken(credential: androidx.credentials.Credential): Result<String> {
        if (credential is CustomCredential &&
            credential.type == GoogleIdTokenCredential.TYPE_GOOGLE_ID_TOKEN_CREDENTIAL
        ) {
            val googleCred = GoogleIdTokenCredential.createFrom(credential.data)
            return Result.success(googleCred.idToken)
        }
        return Result.failure(IllegalStateException("Unexpected credential type returned by Google."))
    }

    suspend fun clearCredentialState(context: Context) {
        runCatching {
            CredentialManager.create(context)
                .clearCredentialState(ClearCredentialStateRequest())
        }
    }
}
