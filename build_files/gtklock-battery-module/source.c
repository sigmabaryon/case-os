// Minimal battery status module for gtklock 4.0.
// Reads /sys/class/power_supply/BAT* and hides completely when no battery is present.

#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "gtklock-module.h"

#define MODULE_DATA(x) (x->module_data[self_id])
#define BAT(x) ((struct battery_ui *)MODULE_DATA(x))

struct battery_ui {
	GtkWidget *revealer;
	GtkWidget *box;
	GtkWidget *label;
};

const gchar module_name[] = "battery";
const guint module_major_version = 4;
const guint module_minor_version = 0;

static int self_id;
static struct GtkLock *g_gtklock = NULL;
static guint g_timer = 0;

GOptionEntry module_entries[] = {
	{ NULL },
};

static gboolean read_battery_text(char *out, size_t out_len) {
	DIR *dir = opendir("/sys/class/power_supply");
	if (!dir) return FALSE;

	struct dirent *ent;
	gboolean found = FALSE;
	while ((ent = readdir(dir)) != NULL) {
		if (strncmp(ent->d_name, "BAT", 3) != 0) continue;

		char cap_path[256], stat_path[256];
		snprintf(cap_path, sizeof(cap_path), "/sys/class/power_supply/%s/capacity", ent->d_name);
		snprintf(stat_path, sizeof(stat_path), "/sys/class/power_supply/%s/status", ent->d_name);

		FILE *fc = fopen(cap_path, "r");
		if (!fc) continue;
		int cap = -1;
		if (fscanf(fc, "%d", &cap) != 1) {
			fclose(fc);
			continue;
		}
		fclose(fc);

		char status[64] = "";
		FILE *fs = fopen(stat_path, "r");
		if (fs) {
			if (fgets(status, sizeof(status), fs)) {
				status[strcspn(status, "\r\n")] = '\0';
			}
			fclose(fs);
		}

		const char *icon = "";
		if (strcmp(status, "Charging") == 0) icon = "";
		else if (cap <= 15) icon = "";
		else if (cap <= 40) icon = "";
		else if (cap <= 65) icon = "";
		else if (cap <= 85) icon = "";

		if (status[0] && strcmp(status, "Discharging") != 0 && strcmp(status, "Unknown") != 0)
			snprintf(out, out_len, "%s  %d%% · %s", icon, cap, status);
		else
			snprintf(out, out_len, "%s  %d%%", icon, cap);

		found = TRUE;
		break;
	}
	closedir(dir);
	return found;
}

static void update_window(struct Window *win) {
	if (!win || !BAT(win)) return;
	char buf[128];
	if (read_battery_text(buf, sizeof(buf))) {
		gtk_label_set_text(GTK_LABEL(BAT(win)->label), buf);
		gtk_widget_show_all(BAT(win)->revealer);
		gtk_revealer_set_reveal_child(GTK_REVEALER(BAT(win)->revealer), !g_gtklock->hidden);
	} else {
		gtk_revealer_set_reveal_child(GTK_REVEALER(BAT(win)->revealer), FALSE);
		gtk_widget_hide(BAT(win)->revealer);
	}
}

static gboolean refresh_all(gpointer user_data) {
	(void)user_data;
	if (!g_gtklock || !g_gtklock->windows) return G_SOURCE_CONTINUE;
	for (guint i = 0; i < g_gtklock->windows->len; i++) {
		struct Window *win = g_array_index(g_gtklock->windows, struct Window *, i);
		update_window(win);
	}
	return G_SOURCE_CONTINUE;
}

void on_activation(struct GtkLock *gtklock, int id) {
	self_id = id;
	g_gtklock = gtklock;
	g_timer = g_timeout_add_seconds(30, refresh_all, NULL);
}

void on_window_create(struct GtkLock *gtklock, struct Window *win) {
	(void)gtklock;
	struct battery_ui *ui = g_malloc0(sizeof(struct battery_ui));
	ui->revealer = gtk_revealer_new();
	gtk_revealer_set_transition_type(GTK_REVEALER(ui->revealer), GTK_REVEALER_TRANSITION_TYPE_CROSSFADE);
	gtk_widget_set_halign(ui->revealer, GTK_ALIGN_END);
	gtk_widget_set_valign(ui->revealer, GTK_ALIGN_START);
	gtk_widget_set_name(ui->revealer, "battery-revealer");

	ui->box = gtk_box_new(GTK_ORIENTATION_HORIZONTAL, 6);
	gtk_widget_set_name(ui->box, "battery-box");

	ui->label = gtk_label_new("");
	gtk_widget_set_name(ui->label, "battery-label");
	gtk_container_add(GTK_CONTAINER(ui->box), ui->label);
	gtk_container_add(GTK_CONTAINER(ui->revealer), ui->box);
	gtk_overlay_add_overlay(GTK_OVERLAY(win->overlay), ui->revealer);

	MODULE_DATA(win) = ui;
	update_window(win);
}

void on_window_destroy(struct GtkLock *gtklock, struct Window *win) {
	(void)gtklock;
	if (BAT(win)) {
		g_free(BAT(win));
		MODULE_DATA(win) = NULL;
	}
}

void on_idle_hide(struct GtkLock *gtklock) {
	if (!gtklock->windows) return;
	for (guint i = 0; i < gtklock->windows->len; i++) {
		struct Window *win = g_array_index(gtklock->windows, struct Window *, i);
		if (BAT(win)) gtk_revealer_set_reveal_child(GTK_REVEALER(BAT(win)->revealer), FALSE);
	}
}

void on_idle_show(struct GtkLock *gtklock) {
	(void)gtklock;
	refresh_all(NULL);
}

void g_module_unload(GModule *m) {
	(void)m;
	if (g_timer) {
		g_source_remove(g_timer);
		g_timer = 0;
	}
}
