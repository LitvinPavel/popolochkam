package ru.pvlitvin.popolochkam;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.widget.RemoteViews;

public class QuickActionsWidgetProvider extends AppWidgetProvider {

    public static final String EXTRA_WIDGET_ROUTE = "widget_route";

    @Override
    public void onUpdate(Context context, AppWidgetManager appWidgetManager, int[] appWidgetIds) {
        for (int appWidgetId : appWidgetIds) {
            updateAppWidget(context, appWidgetManager, appWidgetId);
        }
    }

    static void updateAppWidget(Context context, AppWidgetManager appWidgetManager, int appWidgetId) {
        RemoteViews views = new RemoteViews(context.getPackageName(), R.layout.widget_quick_actions);

        views.setOnClickPendingIntent(
            R.id.widget_btn_voice,
            createLaunchIntent(context, "VOICE", "/?record=1", 101)
        );
        views.setOnClickPendingIntent(
            R.id.widget_btn_new_task,
            createLaunchIntent(context, "NEW_TASK", "/?kind=task&mode=text", 102)
        );
        views.setOnClickPendingIntent(
            R.id.widget_btn_new_idea,
            createLaunchIntent(context, "NEW_IDEA", "/?kind=idea&mode=text", 103)
        );
        views.setOnClickPendingIntent(
            R.id.widget_btn_tasks_list,
            createLaunchIntent(context, "TASKS", "/tasks", 104)
        );
        views.setOnClickPendingIntent(
            R.id.widget_btn_ideas_list,
            createLaunchIntent(context, "IDEAS", "/ideas", 105)
        );
        views.setOnClickPendingIntent(
            R.id.widget_btn_brain,
            createLaunchIntent(context, "BRAIN", "/brain", 106)
        );

        appWidgetManager.updateAppWidget(appWidgetId, views);
    }

    private static PendingIntent createLaunchIntent(
        Context context,
        String actionKey,
        String route,
        int requestCode
    ) {
        Intent intent = new Intent(context, MainActivity.class);
        intent.setAction("ru.pvlitvin.popolochkam.WIDGET_ACTION_" + actionKey);
        intent.putExtra(EXTRA_WIDGET_ROUTE, route);
        intent.addFlags(
            Intent.FLAG_ACTIVITY_NEW_TASK
                | Intent.FLAG_ACTIVITY_SINGLE_TOP
                | Intent.FLAG_ACTIVITY_CLEAR_TOP
        );

        int flags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            flags |= PendingIntent.FLAG_IMMUTABLE;
        }
        return PendingIntent.getActivity(context, requestCode, intent, flags);
    }
}
