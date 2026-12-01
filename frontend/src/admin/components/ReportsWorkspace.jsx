import { REPORT_TABS, reportRangeLabel } from '../lib/reports.js'
import ReportFilters from './ReportFilters.jsx'
import ReportChart from './ReportChart.jsx'
import ReportSummary from './ReportSummary.jsx'
import ReportTable from './ReportTable.jsx'
import ReportBreakdown from './ReportBreakdown.jsx'
import { PurchaseReportSummary, PurchaseReportBreakdown, PurchaseReportTable } from './PurchaseReport.jsx'
import './Reports.css'

export default function ReportsWorkspace({ tab, tabs, filter, onTab, onApply, options, state, page, onPage, onProduct, onSort, onCancelled, cancelledOpen, onDelivered, deliveredOpen, canViewPurchases, children }) {
  const period = state.data?.Period
  const purchases = tab === 'purchases'
  return <section aria-label="Báo cáo thống kê" className="flex min-w-0 flex-col gap-5 font-admin text-admin-text">
    <header className="flex flex-wrap items-center justify-between gap-3"><h2 className="m-0 text-xl font-bold">{purchases ? 'Thống kê đơn nhập hàng' : tab === 'orders' ? 'Thống kê đơn hàng' : 'Thống kê doanh thu'}</h2><button type="button" disabled={state.loading || options.loading} onClick={() => { state.refresh(); options.refresh() }} className="report-button">Làm mới</button></header>
    <nav aria-label="Loại báo cáo" className="flex w-fit max-w-full flex-wrap gap-1 rounded-xl border border-admin-border bg-white p-1">{tabs.map((id) => <button key={id} type="button" aria-current={tab === id ? 'page' : undefined} onClick={() => onTab(id)} className={'cursor-pointer rounded-lg border-0 px-5 py-2.5 text-sm ' + (tab === id ? 'bg-admin-blue font-semibold text-white' : 'bg-transparent font-medium text-admin-muted hover:bg-admin-soft')}>{REPORT_TABS[id]}</button>)}</nav>
    <ReportFilters key={tab + JSON.stringify(filter)} tab={tab} value={filter} options={options.data ?? {}} loading={options.loading} error={options.error} onApply={onApply} />
    {options.error && <button type="button" onClick={options.refresh} className="w-fit cursor-pointer border-0 bg-transparent p-0 text-sm text-admin-blue underline">Thử lại danh sách bộ lọc</button>}
    {period && <div className="flex flex-wrap items-center justify-between gap-2 text-sm"><p className="m-0 font-medium">Đang xem: {reportRangeLabel(period.DateFrom, period.DateTo)} <span className="font-normal text-admin-muted">· Múi giờ GMT+7</span></p><span className="text-xs text-admin-muted">{tab === 'revenue' ? 'Ghi nhận theo ngày giao hàng' : purchases ? 'Theo ngày tạo phiếu nhập' : 'Theo ngày đặt hàng'}</span></div>}
    {purchases ? <PurchaseReportSummary data={state.data?.Summary} loading={state.loading} error={state.error} /> : <ReportSummary tab={tab} data={state.data?.Summary} loading={state.loading} error={state.error} filtered={!!(filter.product_id || filter.brand_id || filter.category_id)} onCancelled={onCancelled} cancelledOpen={cancelledOpen} onDelivered={onDelivered} deliveredOpen={deliveredOpen} />}
    {children}
    <div className="grid min-w-0 grid-cols-[minmax(0,2fr)_minmax(260px,1fr)] gap-5 max-[1200px]:grid-cols-1"><ReportChart tab={tab} points={state.data?.Chart} loading={state.loading} error={state.error} onRetry={state.refresh} />{purchases ? <PurchaseReportBreakdown state={state} /> : <ReportBreakdown tab={tab} state={state} onProduct={onProduct} />}</div>
    {purchases ? <PurchaseReportTable state={state} page={page} onPage={onPage} canViewPurchases={canViewPurchases} /> : <ReportTable tab={tab} state={state} page={page} onPage={onPage} onProduct={onProduct} sort={filter.sort} onSort={onSort} />}
  </section>
}
