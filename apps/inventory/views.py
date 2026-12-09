from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework import status
from .models import InventoryItem, InventoryTransactionLog
from .serializers import InventoryAccessoriesStockSerializer, InventoryTransactionLogSerializer
from apps.hardware_specs.models import BaseAsset  # Importing your hardware model
from django.db.models import Q
from django.db import transaction
# =====================================================================
# 1. عمليات مخزن الإكسسوارات والجرد العام
# =====================================================================

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def inventory_list_create(request):
    if request.method == 'GET':
        if not request.user.has_perm('inventory.view_inventoryitem'):
            return Response({"error": "You do not have permission to view inventory items."}, status=status.HTTP_403_FORBIDDEN)
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response({"error": "You do not have permission to view hardware assets."}, status=status.HTTP_403_FORBIDDEN)

        accessories = InventoryItem.objects.all().order_by('id')
        acc_serializer = InventoryAccessoriesStockSerializer(accessories, many=True)
        
        in_stock_hardware = BaseAsset.objects.select_related('category').filter(status='in_stock').order_by('asset_code')
        
        hardware_data = [
            {
                "id": asset.asset_code,
                "asset_code": asset.asset_code,
                "serial_number": asset.serial_number,
                "brand": asset.brand,
                "model_or_pn": asset.model_or_pn,
                "status": asset.status,
                "category_name": asset.category.name_en if asset.category else None
            }
            for asset in in_stock_hardware
        ]
        
        return Response({
            "accessories_stock": acc_serializer.data,
            "available_in_stock_hardware": hardware_data
        }, status=status.HTTP_200_OK)

    elif request.method == 'POST':
        if not request.user.has_perm('inventory.add_inventoryitem'):
            return Response({"error": "You do not have permission to add items to the inventory."}, status=status.HTTP_403_FORBIDDEN)

        serializer = InventoryAccessoriesStockSerializer(data=request.data)
        if serializer.is_valid():
            with transaction.atomic():
                item = serializer.save()
                initial_qty = item.quantity_in_stock
                cat_name = item.category.name_en if item.category else "Uncategorized"
                
                InventoryTransactionLog.objects.create(
                    user=request.user,
                    action_type='addition',
                    item_type='accessory',
                    inventory_item=item,
                    item_name_snapshot=item.item_name,
                    category_name_snapshot=cat_name,
                    quantity_changed=initial_qty,
                    new_total_quantity=initial_qty,
                    notes=f"New accessory '{item.item_name}' added to stock with initial quantity of {initial_qty}.",
                    branch=item.stored_in_branch.name_en if item.stored_in_branch else None
                )

            return Response(serializer.data, status=status.HTTP_201_CREATED)
            
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    
@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def inventory_detail_update_delete(request, pk):
    try:
        item = InventoryItem.objects.get(id=pk)
    except InventoryItem.DoesNotExist:
        return Response({"error": "Inventory item not found."}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        if not request.user.has_perm('inventory.view_inventoryitem'):
            return Response({"error": "You do not have permission to view this inventory item."}, status=status.HTTP_403_FORBIDDEN)
        serializer = InventoryAccessoriesStockSerializer(item)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method in ['PUT', 'PATCH']:
        if not request.user.has_perm('inventory.change_inventoryitem'):
            return Response({"error": "You do not have permission to update this inventory item."}, status=status.HTTP_403_FORBIDDEN)

        partial = (request.method == 'PATCH')
        serializer = InventoryAccessoriesStockSerializer(item, data=request.data, partial=partial, context={'request': request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        if not request.user.has_perm('inventory.delete_inventoryitem'):
            return Response({"error": "You do not have permission to delete this inventory item."}, status=status.HTTP_403_FORBIDDEN)

        with transaction.atomic():
            cat_name = item.category.name_en if item.category else "Uncategorized"
            # 🌟 Create a deletion log preserving snapshots before deleting
            InventoryTransactionLog.objects.create(
                user=request.user,
                action_type='delete',
                item_type='accessory',
                inventory_item=None,  # Nullified as item will be deleted
                item_name_snapshot=item.item_name,
                category_name_snapshot=cat_name,
                quantity_changed=-item.quantity_in_stock,
                new_total_quantity=0,
                notes=f"Item '{item.item_name}' was deleted from inventory.",
                branch=item.stored_in_branch.name_en if item.stored_in_branch else None
            )
            item.delete()

        return Response({"message": "Inventory stock record deleted successfully."}, status=status.HTTP_200_OK)
# =====================================================================
# 2. تعديل كميات المخزن وتسجيل العمليات (Transactions)
# =====================================================================

@api_view(['POST'])
@permission_classes([IsAuthenticated])  # Ensures request.user is captured
def create_accessory_item(request):  # save to history log
    """
    Creates a new accessory item and logs the creation action.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('inventory.add_inventoryitem'):
        return Response(
            {"error": "You do not have permission to create an inventory item."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    serializer = InventoryAccessoriesStockSerializer(data=request.data)
    if serializer.is_valid():
        item = serializer.save()
        
        # Create Log entry for Addition
        InventoryTransactionLog.objects.create(
            user=request.user,
            action_type='addition',
            item_type='accessory',
            inventory_item=item,
            quantity_changed=item.quantity_in_stock,
            new_total_quantity=item.quantity_in_stock,
            notes=request.data.get('notes', 'Initial stock registration.')
        )
        return Response(serializer.data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def adjust_accessory_stock(request, pk):
    if not request.user.has_perm('inventory.change_inventoryitem'):
        return Response({"error": "You do not have permission to adjust stock quantities."}, status=status.HTTP_403_FORBIDDEN)

    try:
        item = InventoryItem.objects.get(id=pk)
    except InventoryItem.DoesNotExist:
        return Response({"error": "Inventory item not found."}, status=status.HTTP_404_NOT_FOUND)
        
    action = request.data.get('action')
    qty = int(request.data.get('quantity', 0))
    notes = request.data.get('notes', '')

    consumer = request.data.get('consumer')
    branch = request.data.get('branch')
    sector = request.data.get('sector')
    department = request.data.get('department')

    if action not in ['increase', 'decrease'] or qty <= 0:
        return Response({"error": "Invalid action or quantity value."}, status=status.HTTP_400_BAD_REQUEST)

    if action == 'decrease':
        if item.quantity_in_stock < qty:
            return Response({"error": "Insufficient stock balance for this request."}, status=status.HTTP_400_BAD_REQUEST)
        item.quantity_in_stock -= qty
        delta = -qty
    else:
        item.quantity_in_stock += qty
        delta = qty

    item.save()

    cat_name = item.category.name_en if item.category else "Uncategorized"

    log = InventoryTransactionLog.objects.create(
        user=request.user if request.user.is_authenticated else None,
        action_type=action,
        item_type='accessory',
        inventory_item=item,
        item_name_snapshot=item.item_name,
        category_name_snapshot=cat_name,
        quantity_changed=delta,
        new_total_quantity=item.quantity_in_stock,
        notes=notes,
        consumer=consumer,
        branch=branch,
        sector=sector,
        department=department
    )

    return Response({
        "message": f"Stock successfully updated. New balance: {item.quantity_in_stock}",
        "current_stock": item.quantity_in_stock,
        "log_id": log.id
    }, status=status.HTTP_200_OK)

from rest_framework.pagination import PageNumberPagination
class InventoryHistoryPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100


@api_view(["GET"])
@permission_classes([IsAuthenticated])
def inventory_history_list(request):
    """
    API view to get paginated audit log history of inventory movements with categories.
    """
    if not request.user.has_perm("inventory.view_inventorytransactionlog"):
        return Response(
            {"error": "You do not have permission to view inventory transaction history."},
            status=status.HTTP_403_FORBIDDEN,
        )

    # Optimizing query execution with foreign key category lookups
    logs = (
        InventoryTransactionLog.objects.select_related(
            "user",
            "inventory_item",
            "inventory_item__category",
            "hardware_asset",
            "hardware_asset__category",
        )
        .all()
        .order_by("-created_at")
    )

    paginator = InventoryHistoryPagination()
    paginated_logs = paginator.paginate_queryset(logs, request)
    serializer = InventoryTransactionLogSerializer(paginated_logs, many=True)
    return paginator.get_paginated_response(serializer.data)

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_in_stock_assets_by_category(request):
    """
    API view to return all 'in_stock' assets for a given category.
    Handles plural strings (e.g., 'Printers' -> 'Printer').
    """
    category_param = request.query_params.get('category') or request.query_params.get('name')

    if not category_param or not category_param.strip():
        return Response(
            {"error": "Please provide a 'category' parameter (e.g. ?category=printer)."},
            status=status.HTTP_400_BAD_REQUEST
        )

    raw_val = category_param.strip().lower()
    clean_val = raw_val[:-1] if raw_val.endswith('s') and len(raw_val) > 3 else raw_val

    try:
        in_stock_assets = BaseAsset.objects.select_related('category').filter(
            status='in_stock'
        ).filter(
            Q(category__name_en__iexact=raw_val) |
            Q(category__name_en__iexact=clean_val) |
            Q(category__name_ar__icontains=raw_val) |
            Q(category__name_en__icontains=clean_val)
        ).order_by('asset_code')

        results = []
        for asset in in_stock_assets:
            cat = asset.category
            results.append({
                "asset_code": asset.asset_code,
                "serial_number": asset.serial_number,
                "brand": asset.brand,
                "model_or_pn": asset.model_or_pn,
                "status": asset.status,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": getattr(cat, 'name_en', None) if cat else None,
                    "name_ar": getattr(cat, 'name_ar', None) if cat else None,
                    "category_type": getattr(cat, 'category_type', None) if cat else None,
                }
            })

        return Response(results, status=status.HTTP_200_OK)

    except Exception as e:
        return Response({"error": str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)