from django.contrib import admin
from django.utils.html import format_html
from .models import InventoryItem, InventoryTransactionLog


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'item_name',
        'category',
        'brand',
        'part_number',
        'stored_in_branch',
        'get_stock_status',
        'unit',
        'minimum_required_qty',
        'created_at',
    )
    list_filter = (
        'category',
        'stored_in_branch',
        'unit',
        'created_at',
    )
    search_fields = (
        'item_name',
        'brand',
        'part_number',
        'compatible_with_model',
        'storage_location',
        'description',
    )
    ordering = ('id',)

    @admin.display(description='Stock Balance')
    def get_stock_status(self, obj):
        if obj.is_low_stock:
            return format_html(
                '<span style="color: #dc2626; font-weight: bold;">{} (Low Stock)</span>',
                obj.quantity_in_stock
            )
        return format_html(
            '<span style="color: #16a34a; font-weight: bold;">{}</span>',
            obj.quantity_in_stock
        )


@admin.register(InventoryTransactionLog)
class InventoryTransactionLogAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'get_item_name',
        'action_type',
        'item_type',
        'get_quantity_change',
        'new_total_quantity',
        'consumer',
        'branch',
        'user',
        'created_at',
    )
    list_filter = (
        'action_type',
        'item_type',
        'created_at',
    )
    search_fields = (
        'item_name_snapshot',
        'category_name_snapshot',
        'notes',
        'consumer',
        'branch',
        'sector',
        'department',
        'user__username',
    )
    raw_id_fields = ('user', 'inventory_item', 'hardware_asset')
    readonly_fields = (
        'user',
        'action_type',
        'item_type',
        'inventory_item',
        'hardware_asset',
        'item_name_snapshot',
        'category_name_snapshot',
        'quantity_changed',
        'new_total_quantity',
        'notes',
        'created_at',
        'consumer',
        'branch',
        'sector',
        'department',
    )
    ordering = ('-created_at',)

    @admin.display(description='Item')
    def get_item_name(self, obj):
        if obj.item_name_snapshot:
            return obj.item_name_snapshot
        if obj.inventory_item:
            return obj.inventory_item.item_name
        if obj.hardware_asset:
            return f"{obj.hardware_asset.brand} ({obj.hardware_asset.serial_number})"
        return "Unknown Item"

    @admin.display(description='Change')
    def get_quantity_change(self, obj):
        if obj.quantity_changed > 0:
            return format_html('<span style="color: #16a34a; font-weight: bold;">+{}</span>', obj.quantity_changed)
        elif obj.quantity_changed < 0:
            return format_html('<span style="color: #dc2626; font-weight: bold;">{}</span>', obj.quantity_changed)
        return str(obj.quantity_changed)

    # Prevents manual editing of historic audit log entries directly in admin
    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False