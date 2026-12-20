<#ftl output_format="plainText">
<#-- Override of base/email/text/email-verification.ftl @ 26.8.2.
     Appends the brand signature; the body placeholders are unchanged. -->
${msg("emailVerificationBody",link, linkExpiration, realmName,
linkExpirationFormatter(linkExpiration))}

--
rhosocial
