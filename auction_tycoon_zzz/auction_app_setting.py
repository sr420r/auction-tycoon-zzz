from one_dragon.base.config.config_item import ConfigItem
from one_dragon_qt.services.app_setting.app_setting_provider import AppSettingProvider, SettingType
from one_dragon_qt.widgets.app_setting.app_setting_flyout import AppSettingFlyout
from one_dragon_qt.widgets.setting_card.combo_box_setting_card import ComboBoxSettingCard
from one_dragon_qt.widgets.setting_card.spin_box_setting_card import SpinBoxSettingCard
from one_dragon_qt.widgets.setting_card.switch_setting_card import SwitchSettingCard
from one_dragon_qt.widgets.setting_card.yaml_config_adapter import YamlConfigAdapter

from .const import APP_ID
from .strategy import Limits


AGENT_OPTIONS = [
    ConfigItem('通用（未识别代理人）', 'general'),
    ConfigItem('星见雅', 'miyabi'),
    ConfigItem('叶瞬光', 'yexuguang'),
]
RISK_OPTIONS = [
    ConfigItem('保守（推荐）', 'conservative'),
    ConfigItem('平衡', 'balanced_agg'),
    ConfigItem('激进', 'aggressive'),
]


class AuctionSettingsFlyout(AppSettingFlyout):
    def _setup_ui(self, layout):
        self.cards = {
            'auto_actions': SwitchSettingCard(icon='', title='自动购买和出价', margins=self.card_margins),
            'continuous': SwitchSettingCard(
                icon='', title='持续循环', content='开启自动操作后忽略循环局数，按停止键结束（默认 F10）',
                margins=self.card_margins,
            ),
            'match_count': SpinBoxSettingCard(
                icon='', title='循环局数', content='含当前局，1 局结束即停。多局需开启自动购买和出价',
                minimum=1, maximum=99, step=1, margins=self.card_margins,
            ),
            'convert_collectibles': SwitchSettingCard(
                icon='', title='获拍后自动转换藏品', content='获拍后不保留藏品，关闭时由你手动处理',
                margins=self.card_margins,
            ),
            'auto_snipe': SwitchSettingCard(
                icon='', title='信息优势自动抢拍', content='开启自动操作后，在确认费用和信息优势时尝试提前竞拍',
                margins=self.card_margins,
            ),
            'learned_clues': SwitchSettingCard(
                icon='', title='模拟训练选线索（实验）', content='仅在原策略可买的线索中择优，不提高本次报价，不切换正在跟拍的线索',
                margins=self.card_margins,
            ),
            'supplemental_bid': SwitchSettingCard(
                icon='', title='终拍补价（实验）', content='仅自动限价时，多项估值支持时逐口跟价，最多补三次，保留最后一次，可能亏损',
                margins=self.card_margins,
            ),
            'show_hud': SwitchSettingCard(
                icon='', title='显示悬浮估价看板', content='在游戏左上角显示估价、限价与剩余次数',
                margins=self.card_margins,
            ),
        }
        self.cards['clue_budget'] = SpinBoxSettingCard(
            icon='', title='每局线索预算', maximum=100_000_000, step=5_000, margins=self.card_margins,
        )
        self.cards['bid_limit'] = SpinBoxSettingCard(
            icon='', title='终拍出价上限', content='自动随估值、投入和余额更新，也可输入个人最高价',
            maximum=100_000_000, step=500_000, margins=self.card_margins,
        )
        self.cards['bid_limit'].spin_box.setSpecialValueText('自动')
        self.cards['profit'] = SpinBoxSettingCard(
            icon='', title='预留利润', maximum=100_000_000, step=100_000, margins=self.card_margins,
        )
        self.cards['zzz_enabled'] = SwitchSettingCard(
            icon='', title='ZZZ 算法模式',
            content='估值与终拍限价改用 ZZZAuctionAdvisor 1.4.2 引擎；关闭后使用原拍卖大亨算法',
            margins=self.card_margins,
        )
        self.cards['zzz_agent'] = ComboBoxSettingCard(
            icon='', title='ZZZ 代理人', content='影响线索与风险模型；未识别时选通用',
            options_list=list(AGENT_OPTIONS), margins=self.card_margins,
        )
        self.cards['zzz_risk_mode'] = ComboBoxSettingCard(
            icon='', title='ZZZ 风险档位', content='保守对齐日志复现结果；激进更愿意跟价',
            options_list=list(RISK_OPTIONS), margins=self.card_margins,
        )
        for card in self.cards.values():
            layout.addWidget(card)

    def init_config(self):
        config = self.ctx.run_context.get_config(APP_ID, self.ctx.current_instance_idx, self.group_id)
        defaults = Limits()
        for key, card in self.cards.items():
            if key.startswith('zzz_'):
                continue
            card.init_with_adapter(YamlConfigAdapter(config, key, default_val=getattr(defaults, key, 1 if key == 'match_count' else False)))
        self.cards['zzz_enabled'].init_with_adapter(
            YamlConfigAdapter(config, 'zzz_enabled', default_val=True))
        self.cards['zzz_agent'].init_with_adapter(
            YamlConfigAdapter(config, 'zzz_agent', default_val='general'))
        self.cards['zzz_risk_mode'].init_with_adapter(
            YamlConfigAdapter(config, 'zzz_risk_mode', default_val='conservative'))


class AuctionAppSetting(AppSettingProvider):
    app_id = APP_ID
    setting_type = SettingType.FLYOUT

    @staticmethod
    def get_setting_cls():
        return AuctionSettingsFlyout
