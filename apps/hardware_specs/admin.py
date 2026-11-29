from django.contrib import admin
from .models import (
    AssetCategory,
    BaseAsset,
    ComputerAsset,
    PrinterAsset,
    MonitorAsset,
    TabletAsset,
    NetworkDeviceAsset,
)


@admin.register(AssetCategory)
class AssetCategoryAdmin(admin.ModelAdmin):
    list_display = ("id", "name_en", "name_ar", "code", "category_type", "created_at")
    list_filter = ("category_type",)
    search_fields = ("name_en", "name_ar", "code")
    ordering = ("id",)


@admin.register(BaseAsset)
class BaseAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "category",
        "status",
        "delivery_date",
        "created_at",
    )
    list_filter = ("status", "category", "created_at")
    search_fields = ("asset_code", "serial_number", "brand", "model_or_pn")
    readonly_fields = ("created_at", "updated_at")
    ordering = ("-created_at",)


@admin.register(ComputerAsset)
class ComputerAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "pc_type",
        "processor",
        "memory_ram",
        "hard_disk",
        "status",
    )
    list_filter = ("pc_type", "status", "category")
    search_fields = (
        "asset_code",
        "serial_number",
        "brand",
        "model_or_pn",
        "processor",
        "memory_ram",
        "hard_disk",
    )
    readonly_fields = ("created_at", "updated_at")
    
    fieldsets = (
        ("Basic Asset Info", {
            "fields": ("asset_code", "category", "status", "brand", "model_or_pn", "serial_number", "description", "delivery_date")
        }),
        ("Computer Specifications", {
            "fields": ("pc_type", "processor", "memory_ram", "hard_disk")
        }),
        ("Attached Monitor", {
            "classes": ("collapse",),
            "fields": ("monitor_brand", "monitor_model", "monitor_inches", "monitor_serial")
        }),
        ("Attached Peripherals & Accessories", {
            "classes": ("collapse",),
            "fields": (
                "keyboard_brand", "keyboard_model", "keyboard_serial",
                "mouse_brand", "mouse_model", "mouse_serial",
                "bag_brand", "bag_model_or_description"
            )
        }),
        ("Timestamps", {
            "fields": ("created_at", "updated_at")
        }),
    )


@admin.register(PrinterAsset)
class PrinterAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "printer_type",
        "technology",
        "ip_address_eth",
        "status",
    )
    list_filter = ("technology", "multifunctions", "status")
    search_fields = (
        "asset_code",
        "serial_number",
        "brand",
        "model_or_pn",
        "cartridge_number",
        "ip_address_eth",
    )
    readonly_fields = ("created_at", "updated_at")


@admin.register(MonitorAsset)
class MonitorAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "inches",
        "is_meeting_room_tv",
        "is_curved",
        "status",
    )
    list_filter = ("inches", "is_meeting_room_tv", "is_curved", "status")
    search_fields = ("asset_code", "serial_number", "brand", "model_or_pn", "part_number")
    readonly_fields = ("created_at", "updated_at")


@admin.register(TabletAsset)
class TabletAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "device_item_type",
        "storage_ram",
        "status",
    )
    list_filter = ("device_item_type", "status")
    search_fields = ("asset_code", "serial_number", "brand", "model_or_pn")
    readonly_fields = ("created_at", "updated_at")


@admin.register(NetworkDeviceAsset)
class NetworkDeviceAssetAdmin(admin.ModelAdmin):
    list_display = (
        "asset_code",
        "brand",
        "model_or_pn",
        "serial_number",
        "device_type",
        "ports_count",
        "ip_address",
        "status",
    )
    list_filter = ("device_type", "status")
    search_fields = ("asset_code", "serial_number", "brand", "mac_address", "ip_address")
    readonly_fields = ("created_at", "updated_at")