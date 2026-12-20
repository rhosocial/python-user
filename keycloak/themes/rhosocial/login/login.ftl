<#-- Override of keycloak.v2@26.8.2 login.ftl.
     Only cosmetic markup and whitespace-safe formatting differ from the
     parent: the <p class="rhosocial-intro"> tagline is added and the
     username label assignment is rewritten without changing its value.
     Every form, field, hidden input and action is preserved verbatim.
     Re-diff against the parent on every Keycloak upgrade. -->
<#import "template.ftl" as layout>
<#import "field.ftl" as field>
<#import "buttons.ftl" as buttons>
<#import "social-providers.ftl" as identityProviders>
<#import "passkeys.ftl" as passkeys>
<@layout.registrationLayout
    displayMessage=!messagesPerField.existsError('username','password')
    displayInfo=realm.password && realm.registrationAllowed && !registrationDisabled??;
    section>
<!-- template: login.ftl (rhosocial) -->

    <#if section = "header">
        ${msg("loginAccountTitle")}
    <#elseif section = "form">
        <p class="rhosocial-intro">${msg("rhosocialLoginTagline")}</p>
        <div id="kc-form">
          <div id="kc-form-wrapper">
            <#if realm.password>
                <form id="kc-form-login" class="${properties.kcFormClass!}"
                      onsubmit="login.disabled = true; return true;"
                      action="${url.loginAction}" method="post"
                      novalidate="novalidate">
                    <#if !usernameHidden??>
                        <#if !realm.loginWithEmailAllowed>
                            <#assign label = msg("username")>
                        <#elseif !realm.registrationEmailAsUsername>
                            <#assign label = msg("usernameOrEmail")>
                        <#else>
                            <#assign label = msg("email")>
                        </#if>
                        <@field.input name="username" label=label
                            error=messagesPerField.getFirstError('username','password')
                            autofocus=true
                            autocomplete="${(enableWebAuthnConditionalUI?has_content)?then(
                                'username webauthn', 'username')}"
                            value=login.username!'' />
                        <@field.password name="password" label=msg("password") error=""
                            forgotPassword=realm.resetPasswordAllowed
                            autofocus=usernameHidden?? autocomplete="current-password">
                            <#if realm.rememberMe && !usernameHidden??>
                                <@field.checkbox name="rememberMe"
                                    label=msg("rememberMe") value=login.rememberMe?? />
                            </#if>
                        </@field.password>
                    <#else>
                        <@field.password name="password" label=msg("password")
                            forgotPassword=realm.resetPasswordAllowed
                            autofocus=usernameHidden?? autocomplete="current-password">
                            <#if realm.rememberMe && !usernameHidden??>
                                <@field.checkbox name="rememberMe"
                                    label=msg("rememberMe") value=login.rememberMe?? />
                            </#if>
                        </@field.password>
                    </#if>

                    <input type="hidden" id="id-hidden-input" name="credentialId"
                        <#if auth.selectedCredential?has_content>
                            value="${auth.selectedCredential}"
                        </#if>/>
                    <@buttons.loginButton />
                </form>
            </#if>
            </div>
        </div>
        <@passkeys.conditionalUIData />
    <#elseif section = "socialProviders" >
        <#if realm.password && social.providers?? && social.providers?has_content>
            <@identityProviders.show social=social/>
        </#if>
    <#elseif section = "info" >
        <#if realm.password && realm.registrationAllowed && !registrationDisabled??>
            <div id="kc-registration-container">
                <div id="kc-registration">
                    <span>${msg("noAccount")}
                        <a href="${url.registrationUrl}">${msg("doRegister")}</a></span>
                </div>
            </div>
        </#if>
    </#if>

</@layout.registrationLayout>
