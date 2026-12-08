class NodeA:
    def call_b(self, b_instance):
        return b_instance.execute_a(self)

class NodeB:
    def execute_a(self, a_instance):
        return "RESOLVED_CYCLE"
