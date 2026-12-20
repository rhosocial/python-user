<#-- Override of base/email/html/email-verification.ftl @ 26.8.2.
     Body text comes from the message bundle; only the shell is ours. -->
<#import "template.ftl" as layout>
<@layout.emailLayout>
${kcSanitize(msg("emailVerificationBodyHtml",link, linkExpiration, realmName,
linkExpirationFormatter(linkExpiration)))?no_esc}
</@layout.emailLayout>
