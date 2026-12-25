app_name = "lab_desk"
app_title = "Lab Desk"
app_publisher = "Example"
app_description = "Worked example"
app_email = "dev@example.com"
app_license = "mit"

permission_query_conditions = {
	"Lab Request": "lab_desk.lab_desk.doctype.lab_request.lab_request.get_permission_query_conditions",
}
has_permission = {
	"Lab Request": "lab_desk.lab_desk.doctype.lab_request.lab_request.has_permission",
}
