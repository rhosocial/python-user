<#ftl output_format="plainText">
<#-- Override of base/email/text/executeActions.ftl @ 26.8.2. -->
<#assign requiredActionsText><#if requiredActions??><#list requiredActions><#items as reqActionItem>${msg("requiredAction.${reqActionItem}")}<#sep>, </#items></#list><#else></#if></#assign>

${msg("executeActionsBody",link, linkExpiration, realmName, requiredActionsText,
linkExpirationFormatter(linkExpiration))}

--
rhosocial
