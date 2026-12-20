<#macro emailLayout>
<#--
  Branded shell for every HTML email of the rhosocial theme.
  Inline styles only: mail clients strip <style> blocks and do not support
  CSS custom properties. Colours mirror the login theme's light palette.
-->
<html lang="${locale.language}" dir="${(ltr)?then('ltr','rtl')}">
<body style="margin:0;padding:0;background-color:#f5f6f8;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
         style="background-color:#f5f6f8;">
    <tr>
      <td align="center" style="padding:24px 12px;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"
               style="max-width:560px;background-color:#ffffff;border:1px solid #d8dce3;
                      border-radius:10px;">
          <tr>
            <td style="padding:20px 24px 4px;font-family:system-ui,-apple-system,
                       'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;
                       font-size:18px;font-weight:700;color:#1c2230;">rhosocial</td>
          </tr>
          <tr>
            <td style="padding:8px 24px 20px;font-family:system-ui,-apple-system,
                       'Segoe UI',Roboto,'Helvetica Neue',Arial,sans-serif;
                       font-size:15px;line-height:1.55;color:#1c2230;">
              <#nested>
            </td>
          </tr>
          <tr>
            <td style="padding:12px 24px 20px;border-top:1px solid #d8dce3;
                       font-family:system-ui,-apple-system,'Segoe UI',Roboto,
                       'Helvetica Neue',Arial,sans-serif;font-size:12px;
                       color:#667085;">rhosocial</td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
</#macro>
