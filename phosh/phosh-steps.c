/* phosh quick setting: today's steps from motiond, tap opens the app.
 * phosh-devel has no widget headers, so the parent class size comes from g_type_query(). */
#include <gio/gdesktopappinfo.h>
#include <gtk/gtk.h>
#include <phosh-plugin.h>

#define FILE_ "/var/lib/motiond/steps.csv"
#define APP "ru.toxblh.Op6tSteps"

GType phosh_quick_setting_get_type (void);
GType phosh_status_icon_get_type (void);
gpointer phosh_shell_get_default (void);
void phosh_shell_fold_top_panel (gpointer shell);

static void
refresh (GtkWidget *self)
{
  g_autofree char *text = NULL, *info = NULL;
  g_autoptr (GDateTime) now = g_date_time_new_now_local ();
  g_autofree char *key = g_date_time_format (now, "%F,");
  GObject *icon = g_object_get_data (G_OBJECT (self), "steps-icon");
  const char *p = NULL;

  if (g_file_get_contents (FILE_, &text, NULL, NULL))
    p = strstr (text, key);
  info = g_strdup_printf ("Шаги: %" G_GUINT64_FORMAT, p ? g_ascii_strtoull (p + strlen (key), NULL, 10) : 0);
  g_object_set (icon, "info", info, NULL);
}

static void
on_clicked (GtkWidget *self)
{
  g_autoptr (GDesktopAppInfo) app = g_desktop_app_info_new (APP ".desktop");
  g_autoptr (GdkAppLaunchContext) ctx = gdk_display_get_app_launch_context (gtk_widget_get_display (self));
  g_autoptr (GError) err = NULL;

  if (!app || !g_app_info_launch (G_APP_INFO (app), NULL, G_APP_LAUNCH_CONTEXT (ctx), &err))
    g_warning ("steps: %s", err ? err->message : "no " APP ".desktop");
  else
    phosh_shell_fold_top_panel (phosh_shell_get_default ());
}

static void
steps_init (GTypeInstance *self, gpointer klass)
{
  GObject *icon = g_object_new (phosh_status_icon_get_type (), "visible", TRUE, "pixel-size", 16,
                                "icon-name", APP "-symbolic", NULL);
  g_autoptr (GFile) file = g_file_new_for_path (FILE_);
  GFileMonitor *mon = g_file_monitor_file (file, G_FILE_MONITOR_WATCH_MOVES, NULL, NULL);

  g_object_set_data_full (G_OBJECT (self), "steps-icon", g_object_ref_sink (icon), g_object_unref);
  g_object_set (self, "visible", TRUE, "status-icon", icon, NULL);
  g_signal_connect (self, "clicked", G_CALLBACK (on_clicked), NULL);
  /* shown again (panel unfolded): midnight may have passed without a step */
  g_signal_connect (self, "map", G_CALLBACK (refresh), NULL);
  if (mon) {
    g_signal_connect_object (mon, "changed", G_CALLBACK (refresh), self, G_CONNECT_SWAPPED);
    g_object_set_data_full (G_OBJECT (self), "steps-monitor", mon, g_object_unref);
  }
  refresh (GTK_WIDGET (self));
}

G_MODULE_EXPORT void
g_io_module_load (GIOModule *module)
{
  GTypeQuery q;

  g_type_module_use (G_TYPE_MODULE (module));   /* static type below: never unload */
  g_type_query (phosh_quick_setting_get_type (), &q);
  g_io_extension_point_implement (PHOSH_PLUGIN_EXTENSION_POINT_QUICK_SETTING_WIDGET,
                                  g_type_register_static_simple (q.type, "Op6tStepsQuickSetting", q.class_size, NULL,
                                                                 q.instance_size, steps_init, 0),
                                  "op6t-steps", 10);
}

G_MODULE_EXPORT void
g_io_module_unload (GIOModule *module)
{
}

G_MODULE_EXPORT char **
g_io_phosh_plugin_op6t_steps_query (void)
{
  char *points[] = {(char *) PHOSH_PLUGIN_EXTENSION_POINT_QUICK_SETTING_WIDGET, NULL};
  return g_strdupv (points);
}
