from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response
from rest_framework import status
from django.db.models import Count, Q
from django.db.models import ProtectedError

from rest_framework.permissions import IsAuthenticated

from .models import (
    BaseAsset,
    ComputerAsset,
    PrinterAsset,
    TabletAsset,
    MonitorAsset,
    NetworkDeviceAsset,
    AssetCategory,
)
from .serializers import (
    BaseAssetSerializer,
    BaseAssetFlatSerializer,
    ComputerSerializer,
    PrinterSerializer,
    TabletSerializer,
    MonitorSerializer,
    NetworkDeviceSerializer,
)

# =====================================================================
# 1. عمليات الأصول الرئيسية (Hardware Assets CRUD)
# =====================================================================

from django.db.models import Q
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.pagination import PageNumberPagination

from .models import BaseAsset
from .serializers import BaseAssetFlatSerializer


class HardwareAssetPagination(PageNumberPagination):
    page_size = 10
    page_size_query_param = 'page_size'
    max_page_size = 100

    def paginate_queryset(self, queryset, request, view=None):
        page_size = request.query_params.get(self.page_size_query_param)
        no_paginate = request.query_params.get('paginate') == 'false'
        
        if (page_size and page_size == '0') or no_paginate:
            return None
            
        return super().paginate_queryset(queryset, request, view=view)


@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def hardware_asset_list(request):
    if request.method == 'GET':
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view the hardware assets list."},
                status=status.HTTP_403_FORBIDDEN
            )

        # Base optimized queryset using exact model relations
        assets = BaseAsset.objects.select_related(
            'category',
            'computerasset',
            'printerasset',
            'tabletasset',
            'monitorasset',
            'networkdeviceasset',
        ).prefetch_related(
            'custody_history__employee__branch_structure__branch',
            'custody_history__employee__branch_structure__sector',
            'custody_history__employee__branch_structure__department',
            'custody_history__branch_structure__branch',
            'custody_history__branch_structure__sector',
            'custody_history__branch_structure__department'
        ).order_by('-created_at')

        # Extract query parameters
        asset_id = request.query_params.get('asset_id') or request.query_params.get('asset_code')
        category_id = request.query_params.get('category_id')
        category_name = request.query_params.get('category') or request.query_params.get('name')
        asset_status = request.query_params.get('status')
        search_query = request.query_params.get('search')

        # Organizational Query Parameters
        branch = request.query_params.get('branch')
        sector = request.query_params.get('sector')
        department = request.query_params.get('department')

        # 1. Direct Asset Code Filter
        if asset_id and str(asset_id).strip():
            aid = str(asset_id).strip()
            assets = assets.filter(asset_code__icontains=aid)

        # 2. Category Filter
        if category_id:
            assets = assets.filter(category_id=category_id)
        elif category_name and category_name.strip():
            cat_val = category_name.strip()
            assets = assets.filter(
                Q(category__name_en__icontains=cat_val) |
                Q(category__name_ar__icontains=cat_val)
            )

        # 3. Asset Status Filter
        if asset_status and asset_status.strip():
            normalized_status = asset_status.strip().lower().replace(' ', '_')

            status_mappings = {
                'in_stock': 'in_stock',
                'assigned': 'assigned',
                'maintenance': 'maintenance',
                'repair': 'maintenance',
                'scrapped': 'scrapped',
                'disposed': 'scrapped',
            }

            target_status = status_mappings.get(normalized_status, normalized_status)

            if target_status not in ['all', 'all_statuses', '']:
                assets = assets.filter(status__iexact=target_status)

        # 4. Branch Filter
        if branch and branch.strip():
            branch_val = branch.strip()
            assets = assets.filter(
                Q(custody_history__employee__branch_structure__branch__name_en__iexact=branch_val) |
                Q(custody_history__employee__branch_structure__branch__name_ar__iexact=branch_val) |
                Q(custody_history__branch_structure__branch__name_en__iexact=branch_val) |
                Q(custody_history__branch_structure__branch__name_ar__iexact=branch_val)
            ).distinct()

        # 5. Sector Filter
        if sector and sector.strip():
            sector_val = sector.strip()
            assets = assets.filter(
                Q(custody_history__employee__branch_structure__sector__sector_name__iexact=sector_val) |
                Q(custody_history__branch_structure__sector__sector_name__iexact=sector_val)
            ).distinct()

        # 6. Department Filter
        if department and department.strip():
            dept_val = department.strip()
            assets = assets.filter(
                Q(custody_history__employee__branch_structure__department__name__iexact=dept_val) |
                Q(custody_history__branch_structure__department__name__iexact=dept_val)
            ).distinct()

        # 7. Comprehensive Global Search
        if search_query and search_query.strip():
            term = search_query.strip()

            search_filter = (
                Q(asset_code__icontains=term) |
                Q(serial_number__icontains=term) |
                Q(brand__icontains=term) |
                Q(model_or_pn__icontains=term) |
                Q(computerasset__processor__icontains=term) |
                Q(computerasset__pc_type__icontains=term) |
                Q(networkdeviceasset__device_type__icontains=term) |
                Q(custody_history__employee__name_en__icontains=term) |
                Q(custody_history__employee__name_ar__icontains=term) |
                Q(custody_history__employee__full_name__icontains=term)
            )

            assets = assets.filter(search_filter).distinct()

        # Check if any search or filter conditions are active
        has_filter_or_search = any([
            asset_id, category_id, category_name, asset_status, search_query, branch, sector, department
        ])

        # Bypass pagination on active search/filters or explicit page_size=0
        if has_filter_or_search or request.query_params.get('page_size') == '0':
            serializer = BaseAssetFlatSerializer(assets, many=True)
            return Response(serializer.data, status=status.HTTP_200_OK)

        # Default paginated response for initial full list load
        paginator = HardwareAssetPagination()
        page = paginator.paginate_queryset(assets, request)
        if page is not None:
            serializer = BaseAssetFlatSerializer(page, many=True)
            return paginator.get_paginated_response(serializer.data)

        serializer = BaseAssetFlatSerializer(assets, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == 'POST':
        if not request.user.has_perm('hardware_specs.add_baseasset'):
            return Response(
                {"error": "You do not have permission to add a hardware asset."},
                status=status.HTTP_403_FORBIDDEN,
            )

        category_id = request.data.get("category_id") or request.data.get("category")
        if not category_id:
            return Response(
                {"category_id": ["Category is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            category = AssetCategory.objects.get(id=int(category_id))
        except (AssetCategory.DoesNotExist, TypeError, ValueError):
            return Response(
                {"category_id": ["Invalid category ID."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if category.category_type == 'network_asset':
            payload = {
                **request.data,
                "category": category.id,
                "device_type": request.data.get("device_type") or category.name_en,
            }
            serializer = NetworkDeviceSerializer(data=payload)
            if serializer.is_valid():
                net_asset = serializer.save(category=category)
                return Response(
                    BaseAssetFlatSerializer(net_asset).data,
                    status=status.HTTP_201_CREATED,
                )
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        serializer = BaseAssetFlatSerializer(data={**request.data, "category": category.id})
        if serializer.is_valid():
            asset = serializer.save(category=category)
            return Response(BaseAssetFlatSerializer(asset).data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
  
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def maintenance_assets_by_category(request):
    """
    Returns all assets under maintenance OR repaired and ready to receive by category.
    """
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view maintenance assets."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    category_param = request.query_params.get('category')

    if not category_param:
        return Response(
            {'error': 'The "category" query parameter is required. Example: ?category=computer'},
            status=status.HTTP_400_BAD_REQUEST
        )

    # 🔹 Filter for both 'maintenance' and 'Repaired and ready to recieve' statuses
    queryset = BaseAsset.objects.filter(
        status__in=['maintenance', 'Repaired and ready to recieve']
    ).select_related(
        'category', 'computerasset', 'printerasset', 'tabletasset', 'monitorasset'
    ).prefetch_related(
        'custody_history__employee__branch_structure__branch',
        'custody_history__employee__branch_structure__sector',
        'custody_history__employee__branch_structure__department'
    )

    queryset = queryset.filter(category__name_en__iexact=category_param).order_by('-created_at')

    serializer = BaseAssetFlatSerializer(queryset, many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)




@api_view(['GET'])
@permission_classes([IsAuthenticated])
def hardware_asset_instock_count(request):
    """
    Returns the total number of hardware assets that are currently 'in_stock'.
    """
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view stock counts."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    instock_count = BaseAsset.objects.filter(status='in_stock').count()
    
    return Response(
        {
            "status": "success",
            "in_stock_count": instock_count
        }, 
        status=status.HTTP_200_OK
    )


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
def hardware_asset_detail(request, pk):
    try:
        asset = BaseAsset.objects.get(asset_code=pk)
    except BaseAsset.DoesNotExist:
        return Response({'error': 'Asset not found'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view this asset's details."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = BaseAssetFlatSerializer(asset)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == 'PUT':
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response(
                {"error": "You do not have permission to update this asset."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        # Use ComputerSerializer if the asset is a ComputerAsset so specs & accessories_others update too
        if hasattr(asset, 'computerasset'):
            serializer = ComputerSerializer(asset.computerasset, data=request.data, partial=True)
        else:
            serializer = BaseAssetSerializer(asset, data=request.data, partial=True)

        if serializer.is_valid():
            serializer.save()
            return Response(BaseAssetFlatSerializer(asset).data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        if not request.user.has_perm('hardware_specs.delete_baseasset'):
            return Response(
                {"error": "You do not have permission to delete this asset."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        asset.delete()
        return Response({'message': 'Asset deleted successfully'}, status=status.HTTP_204_NO_CONTENT)
# =====================================================================
# 2. عمليات الطابعات (Printers CRUD)
# =====================================================================

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def printer_list(request):
    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view the printers list."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        printers = PrinterAsset.objects.all().order_by('-baseasset_ptr_id')
        serializer = PrinterSerializer(printers, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
    
    elif request.method == 'POST':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.add_baseasset'):
            return Response(
                {"error": "You do not have permission to add a printer asset."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = PrinterSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
def printer_detail(request, pk):
    try:
        printer = PrinterAsset.objects.get(baseasset_ptr_id=pk)
    except PrinterAsset.DoesNotExist:
        return Response({'error': 'Printer specs not found'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view this printer's details."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = PrinterSerializer(printer)
        return Response(serializer.data, status=status.HTTP_200_OK)
        
    elif request.method == 'PUT':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response(
                {"error": "You do not have permission to update this printer."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = PrinterSerializer(printer, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        
    elif request.method == 'DELETE':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.delete_baseasset'):
            return Response(
                {"error": "You do not have permission to delete this printer."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        printer.delete()
        return Response({'message': 'Printer specs deleted'}, status=status.HTTP_204_NO_CONTENT)
    
    
# =====================================================================
# 3. عمليات الأجهزة (Computers CRUD)
# =====================================================================  

from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.pagination import PageNumberPagination
from django.db.models import Q
from .models import ComputerAsset
from .serializers import ComputerSerializer

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def computer_list(request):
    """
    List, search, and create ComputerAssets including GPU specs.
    """
    # ------------------------------------------------------------------
    # POST: Create a new ComputerAsset
    # ------------------------------------------------------------------
    if request.method == 'POST':
        if not request.user.has_perm('hardware_specs.add_baseasset'):
            return Response(
                {"error": "You do not have permission to add a computer asset."},
                status=status.HTTP_403_FORBIDDEN,
            )

        category_id = request.data.get("category_id") or request.data.get("category")

        if not category_id:
            return Response(
                {"category_id": ["Computer category is required."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            category_id = int(category_id)
        except (TypeError, ValueError):
            return Response(
                {"category_id": ["Category ID must be a valid number."]},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ComputerSerializer(data=request.data)

        if serializer.is_valid():
            serializer.save(category_id=category_id)
            return Response(serializer.data, status=status.HTTP_201_CREATED)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # ------------------------------------------------------------------
    # GET: List & Search ComputerAssets
    # ------------------------------------------------------------------
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view computer assets."},
            status=status.HTTP_403_FORBIDDEN
        )

    search_query = request.query_params.get('search', '').strip()
    page_size = request.query_params.get('page_size')

    queryset = ComputerAsset.objects.select_related('category')

    if search_query:
        search_conditions = (
            Q(brand__icontains=search_query) |
            Q(model_or_pn__icontains=search_query) |
            Q(serial_number__icontains=search_query) |
            Q(processor__icontains=search_query) |
            Q(memory_ram__icontains=search_query) |
            Q(hard_disk__icontains=search_query) |
            Q(gpu__icontains=search_query)  # 🌟 Added GPU search support
        )
        if search_query.isdigit():
            search_conditions |= Q(asset_code=int(search_query))
        else:
            search_conditions |= Q(asset_code__icontains=search_query)

        queryset = queryset.filter(search_conditions)

    queryset = queryset.order_by('-asset_code')

    if search_query or page_size == '0':
        serializer = ComputerSerializer(queryset, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    paginator = PageNumberPagination()
    paginated_queryset = paginator.paginate_queryset(queryset, request)
    serializer = ComputerSerializer(paginated_queryset, many=True)

    return paginator.get_paginated_response(serializer.data)



@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def computer_detail(request, pk):
    """
    Retrieve, update (full or partial PATCH), or delete a ComputerAsset using asset_code.
    Saves attached peripherals directly into the 'asset_computers' table.
    """
    try:
        computer = ComputerAsset.objects.select_related('category').get(asset_code=pk)
    except ComputerAsset.DoesNotExist:
        return Response(
            {'error': f'Computer asset with code "{pk}" not found.'},
            status=status.HTTP_404_NOT_FOUND
        )

    # 1. Get Details
    if request.method == 'GET':
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response({"error": "Unauthorized to view this asset."}, status=status.HTTP_403_FORBIDDEN)
        serializer = ComputerSerializer(computer)
        return Response(serializer.data, status=status.HTTP_200_OK)

    # 2. Update Details (PUT / PATCH)
    elif request.method in ['PUT', 'PATCH']:
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response({"error": "Unauthorized to update this asset."}, status=status.HTTP_403_FORBIDDEN)

        # Allow partial updates so peripheral assignment doesn't wipe existing RAM/CPU specs
        partial = request.method == 'PATCH' or request.data.get('partial', True)
        serializer = ComputerSerializer(computer, data=request.data, partial=partial)

        if serializer.is_valid():
            category_id = request.data.get("category_id") or request.data.get("category")
            if category_id:
                try:
                    serializer.save(category_id=int(category_id))
                except (TypeError, ValueError):
                    return Response({"category_id": ["Category ID must be a valid integer."]}, status=status.HTTP_400_BAD_REQUEST)
            else:
                serializer.save()

            return Response(serializer.data, status=status.HTTP_200_OK)

        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # 3. Delete Asset
    elif request.method == 'DELETE':
        if not request.user.has_perm('hardware_specs.delete_baseasset'):
            return Response({"error": "Unauthorized to delete this asset."}, status=status.HTTP_403_FORBIDDEN)
        computer.delete()
        return Response({'message': 'Computer asset deleted successfully.'}, status=status.HTTP_204_NO_CONTENT)

    
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def computer_list_by_type(request, pc_type):
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view filtered computer assets."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    clean_type = pc_type.lower()
    if clean_type not in ['desktop', 'laptop']:
        return Response(
            {'error': f"Invalid PC type '{pc_type}'. Choose 'desktop' or 'laptop'."}, 
            status=status.HTTP_400_BAD_REQUEST
        )
        
    computers = ComputerAsset.objects.filter(pc_type__iexact=clean_type).order_by('-asset_code')
    serializer = ComputerSerializer(computers, many=True)
    return Response(serializer.data, status=status.HTTP_200_OK)
# =====================================================================
# 4. عمليات الأجهزة اللوحية (Tablets CRUD)
# =====================================================================

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def tablet_list(request):
    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view the tablet assets list."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        tablets = TabletAsset.objects.all().order_by('-baseasset_ptr_id')
        serializer = TabletSerializer(tablets, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)
        
    elif request.method == 'POST':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.add_baseasset'):
            return Response(
                {"error": "You do not have permission to create a tablet asset."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = TabletSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT', 'DELETE'])
@permission_classes([IsAuthenticated])
def tablet_detail(request, pk):
    try:
        tablet = TabletAsset.objects.get(baseasset_ptr_id=pk)
    except TabletAsset.DoesNotExist:
        return Response({'error': 'Tablet asset not found'}, status=status.HTTP_404_NOT_FOUND)

    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view this tablet's details."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = TabletSerializer(tablet)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == 'PUT':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response(
                {"error": "You do not have permission to update this tablet."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = TabletSerializer(tablet, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.delete_baseasset'):
            return Response(
                {"error": "You do not have permission to delete this tablet."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        tablet.delete()
        return Response({'message': 'Tablet asset deleted successfully'}, status=status.HTTP_204_NO_CONTENT)


# =====================================================================
# 5. التقارير والجرد (Inventory Stock Report)
# =====================================================================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def inventory_stock_report_fast(request):
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view inventory reports."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    categories_data = AssetCategory.objects.annotate(
        quantity_in_stock=Count('assets', filter=Q(assets__status='in_stock')),
        quantity_assigned=Count('assets', filter=Q(assets__status='assigned'))
    ).values('id', 'name_ar', 'name_en', 'code', 'quantity_in_stock', 'quantity_assigned')

    report = list(categories_data)
    for item in report:
        item['total_registered'] = item['quantity_in_stock'] + item['quantity_assigned']

    return Response(report, status=status.HTTP_200_OK)


# =====================================================================
# 6. عمليات التصنيفات المنفصلة (Categories Split CRUD)
# =====================================================================

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_all_categories(request):
    """جلب كافة التصنيفات الموجودة في النظام بدون استثناء"""
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view asset categories."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    categories = AssetCategory.objects.all().order_by('id')
    data = [
        {
            "id": cat.id,
            "name_ar": cat.name_ar,
            "name_en": cat.name_en,
            "category_type": cat.category_type
        } for cat in categories
    ]
    return Response(data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_spare_parts_categories(request):
    """جلب تصنيفات قطع الغيار والاكسسوارات فقط (Spare Parts)"""
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view spare parts categories."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    categories = AssetCategory.objects.filter(category_type='accessory').order_by('id')
    data = [
        {
            "id": cat.id,
            "name_ar": cat.name_ar,
            "name_en": cat.name_en,
            "category_type": cat.category_type
        } for cat in categories
    ]
    return Response(data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_base_asset_categories(request):
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view base asset categories."},
            status=status.HTTP_403_FORBIDDEN
        )

    categories = AssetCategory.objects.filter(category_type='base_asset').order_by('id')
    data = [
        {
            "id": cat.id,
            "name_ar": cat.name_ar,
            "name_en": cat.name_en,
            "category_type": cat.category_type,
        }
        for cat in categories
    ]
    return Response(data, status=status.HTTP_200_OK)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_network_asset_categories(request):
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view network asset categories."},
            status=status.HTTP_403_FORBIDDEN
        )

    categories = AssetCategory.objects.filter(category_type='network_asset').order_by('id')
    data = [
        {
            "id": cat.id,
            "name_ar": cat.name_ar,
            "name_en": cat.name_en,
            "category_type": cat.category_type,
        }
        for cat in categories
    ]
    return Response(data, status=status.HTTP_200_OK)
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_accessory_categories(request):
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_assetcategory'):
        return Response(
            {"error": "You do not have permission to view accessory categories."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    categories = AssetCategory.objects.filter(category_type='accessory').order_by('id')
    data = [
        {
            "id": cat.id,
            "name_ar": cat.name_ar,
            "name_en": cat.name_en,
            "category_type": cat.category_type
        } for cat in categories
    ]
    return Response(data, status=status.HTTP_200_OK)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def post_new_category(request):
    """
    API view to create a new Asset Category.
    🔒 Only users with 'Can add Asset Category' permission can access.
    """
    # 🔒 Authorization Check: Validate database permission
    if not request.user.has_perm('hardware_specs.add_assetcategory'):
        return Response(
            {"error": "You do not have permission to create a category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    name_en = request.data.get('name_en')
    name_ar = request.data.get('name_ar')
    category_type = request.data.get('category_type', 'base_asset')

    if not name_en:
        return Response({"error": "The field 'name_en' is required."}, status=status.HTTP_400_BAD_REQUEST)

    # Updated to support all dynamic tracking inventory choices
    valid_types = ['computer', 'spare_part', 'accessory', 'base_asset', 'network_asset']
    if category_type not in valid_types:
        return Response(
            {"error": f"Invalid category_type. Choose from: {valid_types}"}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    # Check if a category with this English name and type already exists to prevent duplicates
    if AssetCategory.objects.filter(name_en__iexact=name_en, category_type=category_type).exists():
        return Response(
            {"error": f"A category with name '{name_en}' and type '{category_type}' already exists."},
            status=status.HTTP_400_BAD_REQUEST
        )

    category = AssetCategory.objects.create(
        name_en=name_en,
        name_ar=name_ar,
        category_type=category_type
    )

    return Response({
        "message": "Category created successfully.",
        "category": {
            "id": category.id,
            "name_en": category.name_en,
            "name_ar": category.name_ar,
            "category_type": category.category_type
        }
    }, status=status.HTTP_201_CREATED)
    
    
@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def delete_category(request, pk):
    """
    API view to delete an Asset Category.
    🔒 Only users with 'Can delete Asset Category' permission can access.
    """
    # 🔒 Authorization Check: Validate database permission
    if not request.user.has_perm('hardware_specs.delete_assetcategory'):
        return Response(
            {"error": "You do not have permission to delete a category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    try:
        category = AssetCategory.objects.get(id=pk)
        category_name = category.name_en  # Save name before deleting
        category.delete()
        return Response({"message": f"Category '{category_name}' deleted successfully."}, status=status.HTTP_200_OK)
        
    except AssetCategory.DoesNotExist:
        return Response({"error": "Category not found."}, status=status.HTTP_404_NOT_FOUND)
        
    except ProtectedError:
        return Response(
            {"error": "Cannot delete this category because active items are assigned to it."},
            status=status.HTTP_400_BAD_REQUEST
        )


# =====================================================================
# 7. عمليات الشاشات (Monitors CRUD) 
# =====================================================================

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def monitor_list_create(request):
    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view the monitor assets list."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        monitors = MonitorAsset.objects.all().order_by('-baseasset_ptr_id')
        serializer = MonitorSerializer(monitors, many=True)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == 'POST':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.add_baseasset'):
            return Response(
                {"error": "You do not have permission to create a monitor asset."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MonitorSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@api_view(['GET', 'PUT', 'PATCH', 'DELETE'])
@permission_classes([IsAuthenticated])
def monitor_detail_update_delete(request, pk):
    try:
        monitor = MonitorAsset.objects.get(baseasset_ptr_id=pk)
    except MonitorAsset.DoesNotExist:
        try:
            monitor = MonitorAsset.objects.get(id=pk)
        except MonitorAsset.DoesNotExist:
            return Response(
                {"error": f"Monitor with ID {pk} does not exist in the system."}, 
                status=status.HTTP_404_NOT_FOUND
            )

    if request.method == 'GET':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.view_baseasset'):
            return Response(
                {"error": "You do not have permission to view this monitor's details."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MonitorSerializer(monitor)
        return Response(serializer.data, status=status.HTTP_200_OK)

    elif request.method == 'PUT':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response(
                {"error": "You do not have permission to update this monitor."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MonitorSerializer(monitor, data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'PATCH':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.change_baseasset'):
            return Response(
                {"error": "You do not have permission to update this monitor."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        serializer = MonitorSerializer(monitor, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_200_OK)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    elif request.method == 'DELETE':
        # 🔒 Authorization Check
        if not request.user.has_perm('hardware_specs.delete_baseasset'):
            return Response(
                {"error": "You do not have permission to delete this monitor."}, 
                status=status.HTTP_403_FORBIDDEN
            )

        monitor.delete()
        return Response({"message": "Monitor asset successfully deleted."}, status=status.HTTP_200_OK)
    
    
@api_view(['GET'])
@permission_classes([IsAuthenticated])
def get_in_stock_assets_by_category(request):
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view stock assets filtered by category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    category_name = request.query_params.get('category', None)
    
    if not category_name:
        return Response(
            {"error": "Please provide a 'category' parameter in the URL (e.g., ?category=pc)"}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        assets = BaseAsset.objects.select_related(
            'category', 
            'computerasset'
        ).filter(
            status='in_stock'
        ).filter(
            Q(category__name_en__icontains=category_name) | 
            Q(category__name_ar__icontains=category_name)
        ).order_by('-created_at')

        data = []
        for asset in assets:
            cat = asset.category
            
            asset_data = {
                "asset_code": asset.asset_code,
                "serial_number": getattr(asset, 'serial_number', None),
                "brand": getattr(asset, 'brand', None),
                "model_or_pn": getattr(asset, 'model_or_pn', None),
                "status": asset.status,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": cat.name_en if cat else None,
                    "name_ar": cat.name_ar if cat else None,
                }
            }

            if cat and cat.name_en.lower() in ['computer', 'pc', 'laptop']:
                comp_specs = getattr(asset, 'computerasset', None)
                if comp_specs:
                    asset_data["specs"] = {
                        "processor": getattr(comp_specs, 'processor', None),
                        "ram": getattr(comp_specs, 'memory_ram', None),
                        "storage": getattr(comp_specs, 'hard_disk', None),
                    }
                else:
                    asset_data["specs"] = "No hardware specs recorded for this computer"

            data.append(asset_data)

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )
    # 🔒 Authorization Check
    if not request.user.has_perm('hardware_specs.view_baseasset'):
        return Response(
            {"error": "You do not have permission to view stock assets filtered by category."}, 
            status=status.HTTP_403_FORBIDDEN
        )

    category_name = request.query_params.get('category', None)
    
    if not category_name:
        return Response(
            {"error": "Please provide a 'category' parameter in the URL (e.g., ?category=pc)"}, 
            status=status.HTTP_400_BAD_REQUEST
        )

    try:
        assets = BaseAsset.objects.select_related(
            'category', 
            'computerasset'
        ).filter(
            status='in_stock'
        ).filter(
            Q(category__name_en__icontains=category_name) | 
            Q(category__name_ar__icontains=category_name)
        ).order_by('-id')

        data = []
        for asset in assets:
            cat = asset.category
            
            asset_data = {
                "id": asset.id,
                "serial_number": getattr(asset, 'serial_number', None),
                "brand": getattr(asset, 'brand', None),
                "model_or_pn": getattr(asset, 'model_or_pn', None),
                "status": asset.status,
                "category": {
                    "id": cat.id if cat else None,
                    "name_en": cat.name_en if cat else None,
                    "name_ar": cat.name_ar if cat else None,
                }
            }

            if cat and cat.name_en.lower() in ['computer', 'pc', 'laptop']:
                comp_specs = getattr(asset, 'computerasset', None)
                if comp_specs:
                    asset_data["specs"] = {
                        "processor": getattr(comp_specs, 'processor', None),
                        "ram": getattr(comp_specs, 'ram', None),
                        "storage": getattr(comp_specs, 'storage', None),
                        "os": getattr(comp_specs, 'os', None),
                    }
                else:
                    asset_data["specs"] = "No hardware specs recorded for this computer"

            data.append(asset_data)

        return Response(data, status=status.HTTP_200_OK)

    except Exception as e:
        return Response(
            {"error": str(e)},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR
        )