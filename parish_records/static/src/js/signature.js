import { registry } from "@web/core/registry";
import { imageUrl } from "@web/core/utils/urls";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Component, useProps, xml } from "@odoo/owl";

export class PrSignature extends Component {
    static template = xml`
        <div>
            <t t-if="this.value">
                <img t-att-src="this.url" alt="التوقيع" style="max-width:100%"/>
                <button t-if="!this.props.readonly" type="button" t-on-click="this.remove">مسح التوقيع</button>
            </t>
            <t t-elif="!this.props.readonly">
                <canvas width="300" height="100"
                        style="background:#fff; border:1px dashed #555; touch-action:none; max-width:100%"
                        t-on-pointerdown="this.start" t-on-pointermove="this.move"
                        t-on-pointerup="this.stop" t-on-pointercancel="this.stop"/>
                <div>
                    <button type="button" t-on-click="this.adopt">اعتماد التوقيع</button>
                    <button type="button" t-on-click="this.clear">إعادة</button>
                </div>
            </t>
        </div>`;
    props = useProps({ ...standardFieldProps });

    get value() {
        return this.props.record.data[this.props.name];
    }

    get url() {
        const { record, name } = this.props;
        if (this.value.content) {
            return "data:image/png;base64," + this.value.content;
        }
        return imageUrl(record.resModel, record.resId, name, { unique: record.data.write_date });
    }

    point(ev) {
        const canvas = ev.currentTarget;
        const box = canvas.getBoundingClientRect();
        return [
            (ev.clientX - box.left) * (canvas.width / box.width),
            (ev.clientY - box.top) * (canvas.height / box.height),
        ];
    }

    start(ev) {
        this.canvas = ev.currentTarget;
        this.canvas.setPointerCapture(ev.pointerId);
        this.drawing = true;
        const context = this.canvas.getContext("2d");
        context.lineWidth = 2;
        context.lineCap = "round";
        context.beginPath();
        context.moveTo(...this.point(ev));
    }

    move(ev) {
        if (this.drawing) {
            const context = this.canvas.getContext("2d");
            context.lineTo(...this.point(ev));
            context.stroke();
            this.signed = true;
        }
    }

    stop() {
        this.drawing = false;
    }

    clear() {
        this.canvas?.getContext("2d").clearRect(0, 0, this.canvas.width, this.canvas.height);
        this.signed = false;
    }

    adopt() {
        if (this.signed) {
            const content = this.canvas.toDataURL("image/png").split(",")[1];
            this.signed = false;
            this.props.record.update({ [this.props.name]: { filename: "", content } });
        }
    }

    remove() {
        this.props.record.update({ [this.props.name]: false });
    }
}

registry.category("fields").add("pr_signature", {
    component: PrSignature,
    supportedTypes: ["binary"],
    fieldDependencies: [{ name: "write_date", type: "datetime" }],
});