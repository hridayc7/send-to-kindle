import AuthenticationServices
import SwiftUI

struct PassphraseGateView: View {
    @Bindable var vm: PressViewModel
    @Environment(\.colorScheme) private var colorScheme
    @State private var passphrase: String = ""
    @State private var showPassphraseOption: Bool = false

    var body: some View {
        VStack(spacing: 24) {
            Spacer(minLength: 32)

            VStack(spacing: 14) {
                Image("InkStillMark")
                    .resizable()
                    .interpolation(.high)
                    .scaledToFit()
                    .frame(width: 84, height: 84)
                    .clipShape(RoundedRectangle(cornerRadius: 20, style: .continuous))
                    .shadow(color: .black.opacity(0.1), radius: 10, y: 4)

                Text("SimpleInk")
                    .font(.largeTitle.weight(.bold))
                    .foregroundStyle(.primary)

                Text("Turn links, X articles, notes, and screenshots into clean Kindle books — right from the Share Sheet.")
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 12)
            }

            VStack(spacing: 12) {
                // 1. Native Sign in with Apple
                SignInWithAppleButton(.continue) { request in
                    request.requestedScopes = [.fullName, .email]
                } onCompletion: { result in
                    Task { await vm.handleAppleSignInResult(result) }
                }
                .signInWithAppleButtonStyle(colorScheme == .dark ? .white : .black)
                .frame(height: 50)
                .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))
                .disabled(vm.isSigningIn)

                // 2. Native Google Sign-In
                Button {
                    Task { await vm.signInWithGoogle() }
                } label: {
                    HStack(spacing: 10) {
                        Text("G")
                            .font(.headline.weight(.bold))
                        Text(vm.isSigningIn ? "Signing in…" : "Continue with Google")
                            .font(.body.weight(.semibold))
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 50)
                    .foregroundStyle(.primary)
                    .background(EInk.controlFill, in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 12, style: .continuous)
                            .stroke(EInk.cardBorder, lineWidth: 1)
                    )
                }
                .buttonStyle(.plain)
                .disabled(vm.isSigningIn)

                if let error = vm.loginError {
                    Text(error)
                        .font(.footnote)
                        .foregroundStyle(.red)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(Color.red.opacity(0.08), in: RoundedRectangle(cornerRadius: 10, style: .continuous))
                }

                // 3. Discreet owner / reviewer passphrase fallback
                DisclosureGroup("Passphrase Sign-In", isExpanded: $showPassphraseOption) {
                    HStack(spacing: 8) {
                        SecureField("Enter passphrase…", text: $passphrase)
                            .textFieldStyle(.roundedBorder)
                            .onSubmit {
                                Task { await vm.unlockWithPassphrase(passphrase) }
                            }

                        Button("Unlock") {
                            Task { await vm.unlockWithPassphrase(passphrase) }
                        }
                        .font(.subheadline.weight(.semibold))
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .foregroundStyle(EInk.primaryButtonFg)
                        .background(EInk.primaryButtonBg, in: RoundedRectangle(cornerRadius: 8, style: .continuous))
                        .buttonStyle(.plain)
                        .disabled(vm.isSigningIn || passphrase.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    }
                    .padding(.top, 8)
                }
                .font(.footnote.weight(.medium))
                .foregroundStyle(.secondary)
                .padding(.top, 6)
            }
            .padding(20)
            .background(EInk.cardBackground, in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .frame(maxWidth: 420)

            Spacer(minLength: 40)
        }
        .frame(maxWidth: .infinity)
    }
}
