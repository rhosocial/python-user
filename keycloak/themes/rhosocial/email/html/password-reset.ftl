<#-- Override of base/email/html/password-reset.ftl @ 26.8.2. -->
<#import "template.ftl" as layout>
<@layout.emailLayout>
${kcSanitize(msg("passwordResetBodyHtml",link, linkExpiration, realmName,
linkExpirationFormatter(linkExpiration)))?no_esc}
</@layout.emailLayout>
