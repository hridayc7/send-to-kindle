import AuthenticationServices
import SwiftUI

struct PassphraseGateView: View {
    @Bindable var vm: PressViewModel
    @State private var passphrase: String = ""
    @State private var showPassphraseOption: Bool = false

    var body: some View {
        VStack {
            Spacer(minLength: 20)

            VStack(spacing: 16) {
                Image("InkStillMark")
                    .resizable()
                    .interpolation(.high)
                    .scaledToFit()
                    .frame(width: 78, height: 78)
                    .clipShape(RoundedRectangle(cornerRadius: 17, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 17, style: .continuous)
                            .stroke(EInk.ruleSoft, lineWidth: 1)
                    )
                    .padding(.bottom, 2)

                Text("PERSONAL READING PRESS")
                    .eyebrowStyle()

                Text("Read Articles Effortlessly")
                    .font(.system(size: 27, weight: .bold, design: .serif))
                    .foregroundStyle(EInk.ink)
                    .multilineTextAlignment(.center)

                Text("Turn links, X articles, notes, and screenshots into crisp E-Ink books delivered straight to your Kindle or XTEINK.")
                    .font(.system(size: 14))
                    .foregroundStyle(EInk.inkMid)
                    .multilineTextAlignment(.center)
                    .padding(.bottom, 8)

                // 1. Native Sign in with Apple
                SignInWithAppleButton(.continue) { request in
                    request.requestedScopes = [.fullName, .email]
                } onCompletion: { result in
                    Task { await vm.handleAppleSignInResult(result) }
                }
                .signInWithAppleButtonStyle(.black)
                .frame(height: 48)
                .disabled(vm.isSigningIn)

                // 2. Native Google Sign-In (ASWebAuthenticationSession PKCE)
                Button {
                    Task { await vm.signInWithGoogle() }
                } label: {
                    HStack(spacing: 10) {
                        Text("G")
                            .font(.system(size: 16, weight: .bold, design: .serif))
                        Text(vm.isSigningIn ? "Signing in…" : "Continue with Google")
                            .font(.system(size: 15, weight: .semibold))
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 46)
                    .foregroundStyle(EInk.ink)
                    .background(EInk.paper)
                    .overlay(Rectangle().stroke(EInk.ink, lineWidth: 1.5))
                }
                .buttonStyle(.plain)
                .disabled(vm.isSigningIn)

                if let error = vm.loginError {
                    Text(error)
                        .font(.system(size: 13))
                        .foregroundStyle(EInk.ink)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(10)
                        .inkPrintFrame(borderWidth: 1, background: EInk.paperSubtle)
                }

                // 3. Discreet owner passphrase fallback
                DisclosureGroup("Owner Passphrase", isExpanded: $showPassphraseOption) {
                    VStack(spacing: 8) {
                        HStack(spacing: 8) {
                            SecureField("Enter passphrase…", text: $passphrase)
                                .textFieldStyle(.plain)
                                .font(.system(size: 13.5))
                                .foregroundStyle(EInk.ink)
                                .padding(.horizontal, 10)
                                .padding(.vertical, 9)
                                .inkPrintFrame(borderWidth: 1)
                                .onSubmit {
                                    Task { await vm.unlockWithPassphrase(passphrase) }
                                }

                            Button("Unlock") {
                                Task { await vm.unlockWithPassphrase(passphrase) }
                            }
                            .buttonStyle(InkButtonStyle())
                            .disabled(vm.isSigningIn || passphrase.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                        }
                    }
                    .padding(.top, 8)
                }
                .font(.system(size: 11.5, weight: .semibold))
                .foregroundStyle(EInk.inkMuted)
                .tint(EInk.ink)
                .padding(.top, 6)
            }
            .padding(30)
            .frame(maxWidth: 440)
            .inkPrintFrame(borderWidth: 1.5, shadowOffset: 6)

            Spacer(minLength: 40)
        }
        .frame(maxWidth: .infinity)
    }
}
