package ru.pvlitvin.popolochkam;

import android.content.Intent;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;
import com.getcapacitor.BridgeActivity;
import org.json.JSONObject;

public class MainActivity extends BridgeActivity {

    private String pendingWidgetRoute = null;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(SpeechRecognitionPlugin.class);
        super.onCreate(savedInstanceState);

        if (getBridge() != null && getBridge().getWebView() != null) {
            getBridge().getWebView().addJavascriptInterface(new WidgetBridge(), "PopolochkamWidget");
        }

        handleWidgetIntent(getIntent(), false);
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        handleWidgetIntent(intent, true);
    }

    private void handleWidgetIntent(Intent intent, boolean dispatchImmediately) {
        if (intent == null) {
            return;
        }
        String route = intent.getStringExtra(QuickActionsWidgetProvider.EXTRA_WIDGET_ROUTE);
        if (route == null || route.isEmpty()) {
            return;
        }
        intent.removeExtra(QuickActionsWidgetProvider.EXTRA_WIDGET_ROUTE);
        pendingWidgetRoute = route;

        if (dispatchImmediately) {
            dispatchRouteToWebView(route);
        }
    }

    private void dispatchRouteToWebView(String route) {
        if (getBridge() == null) {
            return;
        }
        WebView webView = getBridge().getWebView();
        if (webView == null) {
            return;
        }
        String script = "window.dispatchEvent(new CustomEvent('popolochkam:widget-route', { detail: { route: "
            + JSONObject.quote(route)
            + " } }));";
        webView.post(() -> webView.evaluateJavascript(script, null));
    }

    private class WidgetBridge {
        @JavascriptInterface
        public String consumeInitialRoute() {
            String route = pendingWidgetRoute;
            pendingWidgetRoute = null;
            return route != null ? route : "";
        }
    }
}
