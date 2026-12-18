import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ListController } from "@web/views/list/list_controller";

export class ParishListController extends ListController {
    get showingAll() {
        return Boolean(this.props.context && this.props.context.parish_all);
    }

    toggleAllFields() {
        const key = this.props.resModel.split(".")[1];
        const suffix = this.showingAll ? "action" : "all_action";
        this.actionService.doAction("parish_records." + key + "_" + suffix, { clearBreadcrumbs: true });
    }
}

registry.category("views").add("parish_list", {
    ...listView,
    Controller: ParishListController,
    buttonTemplate: "parish_records.ListView.Buttons",
});
