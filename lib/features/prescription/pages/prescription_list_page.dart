import 'package:flutter/material.dart';

import '../../../core/theme/app_theme.dart';
import '../models/prescription_models.dart';
import '../services/prescription_store.dart';
import 'prescription_page.dart';

/// 我的处方单：我生成的 / 别人分享给我的
class PrescriptionListPage extends StatefulWidget {
  const PrescriptionListPage({super.key});

  @override
  State<PrescriptionListPage> createState() => _PrescriptionListPageState();
}

class _PrescriptionListPageState extends State<PrescriptionListPage> {
  List<PrescriptionData> _mine = [];
  List<PrescriptionData> _shared = [];

  @override
  void initState() {
    super.initState();
    _reload();
  }

  void _reload() {
    setState(() {
      _mine = PrescriptionStore.instance.mine();
      _shared = PrescriptionStore.instance.shared();
    });
  }

  Future<void> _open(PrescriptionData data) async {
    await Navigator.push(
      context,
      MaterialPageRoute(builder: (_) => PrescriptionPage(data: data)),
    );
    if (mounted) _reload();
  }

  @override
  Widget build(BuildContext context) {
    return DefaultTabController(
      length: 2,
      child: Scaffold(
        appBar: AppBar(
          title: const Text('我的处方单', style: TextStyle(fontSize: 16)),
          bottom: const TabBar(
            tabs: [
              Tab(text: '我生成的'),
              Tab(text: '别人分享的'),
            ],
          ),
        ),
        body: TabBarView(
          children: [
            _list(_mine, shared: false),
            _list(_shared, shared: true),
          ],
        ),
      ),
    );
  }

  Widget _list(List<PrescriptionData> items, {required bool shared}) {
    if (items.isEmpty) {
      return Center(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.description_outlined,
                size: 42, color: context.palette.textHint),
            const SizedBox(height: 10),
            Text(
              shared ? '还没有收到别人分享的处方单\n可在主页右上角扫码添加' : '还没有生成处方单\n在病虫害记录详情中生成',
              textAlign: TextAlign.center,
              style: TextStyle(
                  fontSize: 12.5,
                  height: 1.7,
                  color: context.palette.textHint),
            ),
          ],
        ),
      );
    }
    return ListView.separated(
      padding: const EdgeInsets.all(14),
      itemCount: items.length,
      separatorBuilder: (_, __) => const SizedBox(height: 10),
      itemBuilder: (context, index) {
        final data = items[index];
        return Material(
          color: context.palette.surface,
          borderRadius: BorderRadius.circular(14),
          child: InkWell(
            borderRadius: BorderRadius.circular(14),
            onTap: () => _open(data),
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.eco, size: 18, color: AppColors.primary),
                      const SizedBox(width: 6),
                      Expanded(
                        child: Text(
                          '${data.cropName} · ${data.growthStage}',
                          style: const TextStyle(
                              fontSize: 14.5, fontWeight: FontWeight.w700),
                        ),
                      ),
                      Container(
                        padding: const EdgeInsets.symmetric(
                            horizontal: 7, vertical: 2),
                        decoration: BoxDecoration(
                          color: AppColors.primary.withValues(alpha: 0.1),
                          borderRadius: BorderRadius.circular(4),
                        ),
                        child: Text('${data.area.toStringAsFixed(1)} 亩',
                            style: const TextStyle(
                                fontSize: 10.5, color: AppColors.primary)),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    '地块：${data.plotName}\n'
                    '防治：${data.targets.join('、')}\n'
                    '${shared ? '来自：${data.sender} · ' : ''}处方编号：${data.id} · ${data.dateText}',
                    style: TextStyle(
                        fontSize: 11.5,
                        height: 1.7,
                        color: context.palette.textSecondary),
                  ),
                  if (shared)
                    Align(
                      alignment: Alignment.centerRight,
                      child: IconButton(
                        tooltip: '删除',
                        icon: Icon(Icons.delete_outline,
                            size: 18, color: context.palette.textHint),
                        onPressed: () {
                          PrescriptionStore.instance.removeShared(data.id);
                          _reload();
                        },
                      ),
                    ),
                ],
              ),
            ),
          ),
        );
      },
    );
  }
}
