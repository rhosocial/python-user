<#-- Override of base/email/html/email-update-confirmation.ftl @ 26.8.2. -->
<#import "template.ftl" as layout>
<@layout.emailLayout>
${kcSanitize(msg("emailUpdateConfirmationBodyHtml",link, newEmail, realmName,
linkExpirationFormatter(linkExpiration)))?no_esc}
</@layout.emailLayout>
