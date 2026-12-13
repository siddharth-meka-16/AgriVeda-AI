-- Migration 002: Crop lifecycle planting date and plot label for Phase 3

ALTER TABLE crop_profiles ADD COLUMN planted_date TEXT DEFAULT NULL;
ALTER TABLE crop_profiles ADD COLUMN plot_label TEXT NOT NULL DEFAULT 'Plot 1';
